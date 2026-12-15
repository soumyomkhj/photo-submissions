"""Deterministic parsers for dates, entry fees, country, prizes, acceptance rate, and image specs."""

from __future__ import annotations

import re
from datetime import datetime

from photo_ops.db.models import EventType, ImageSpecs

MONTH_FORMATS = (
    "%Y-%m-%d",
    "%d %B %Y",
    "%d %b %Y",
    "%B %d, %Y",
    "%b %d, %Y",
    "%B %d %Y",
    "%b %d %Y",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%d-%m-%Y",
)

DATE_PATTERN = re.compile(
    r"(\d{4}-\d{2}-\d{2}|"
    r"\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{4}|"
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2},?\s+\d{4}|"
    r"\d{1,2}[/-]\d{1,2}[/-]\d{4})",
    re.I,
)

KNOWN_COUNTRIES = [
    "India", "United States", "USA", "United Kingdom", "UK", "France", "Germany",
    "Italy", "Spain", "Japan", "China", "Australia", "Canada", "Brazil", "Poland",
    "Serbia", "Romania", "Turkey", "Greece", "Portugal", "Netherlands", "Belgium",
    "Switzerland", "Austria", "Sweden", "Norway", "Denmark", "Finland", "Hungary",
    "Czech Republic", "Slovakia", "Croatia", "Slovenia", "Bulgaria", "Russia",
    "Ukraine", "Singapore", "Malaysia", "Indonesia", "Thailand", "Vietnam",
    "South Korea", "UAE", "United Arab Emirates", "Qatar", "Saudi Arabia",
    "South Africa", "Egypt", "Morocco", "Mexico", "Argentina", "Chile", "International",
]

KNOWN_SECTIONS = [
    ("Open Color", ("open color", "open colour", "pid color", "pidc")),
    ("Open Monochrome", ("open monochrome", "open mono", "monochrome", "pid mono", "pidm", "black and white", "b&w")),
    ("Nature", ("nature", "nd")),
    ("Wildlife", ("wildlife",)),
    ("Street", ("street", "street photography")),
    ("Portrait", ("portrait", "people", "human")),
    ("Travel", ("travel", "photo travel", "ptd")),
    ("Photojournalism", ("photojournalism", "journalism", "documentary", "pjd")),
    ("Architecture", ("architecture", "urban", "cityscape")),
    ("Fine Art", ("fine art", "conceptual", "creative")),
    ("Landscape", ("landscape",)),
    ("Macro", ("macro", "close-up")),
]


def parse_deadline(text: str) -> str | None:
    if not text:
        return None
    m = DATE_PATTERN.search(text)
    if not m:
        return None
    raw = re.sub(r"\s+", " ", m.group(1).strip())
    for fmt in MONTH_FORMATS:
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def parse_fee(text: str) -> tuple[float | None, str, bool | None]:
    if not text:
        return None, "", None
    low = text.lower()
    cur_map = {
        "$": "USD", "usd": "USD",
        "€": "EUR", "eur": "EUR",
        "£": "GBP", "gbp": "GBP",
        "₹": "INR", "inr": "INR",
    }

    # Prefer amounts explicitly near fee/entry keywords (supports "$15", "USD 15", and "15 USD")
    fee_ctx = re.search(
        r"(?:entry\s*fee|submission\s*fee|registration\s*fee|fee|entry|cost|early\s*bird|per\s*(?:image|entry|section))\s*[:\-]?\s*"
        r"(?:([\$€£₹])\s*(\d+(?:\.\d+)?)|(usd|eur|gbp|inr)\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*(usd|eur|gbp|inr))",
        low,
    )
    if fee_ctx:
        if fee_ctx.group(1):
            sym, amt = fee_ctx.group(1), float(fee_ctx.group(2))
        elif fee_ctx.group(3):
            sym, amt = fee_ctx.group(3), float(fee_ctx.group(4))
        else:
            amt, sym = float(fee_ctx.group(5)), fee_ctx.group(6)
        if amt > 0.0:
            return amt, cur_map.get(sym, ""), False

    patterns = [
        (r"\$\s*(\d+(?:\.\d+)?)", "USD", True),
        (r"usd\s*(\d+(?:\.\d+)?)", "USD", True),
        (r"(\d+(?:\.\d+)?)\s*usd\b", "USD", False),
        (r"€\s*(\d+(?:\.\d+)?)", "EUR", True),
        (r"eur\s*(\d+(?:\.\d+)?)", "EUR", True),
        (r"(\d+(?:\.\d+)?)\s*eur\b", "EUR", False),
        (r"£\s*(\d+(?:\.\d+)?)", "GBP", True),
        (r"(\d+(?:\.\d+)?)\s*gbp\b", "GBP", False),
        (r"₹\s*(\d+(?:\.\d+)?)", "INR", True),
        (r"inr\s*(\d+(?:\.\d+)?)", "INR", True),
        (r"(\d+(?:\.\d+)?)\s*inr\b", "INR", False),
    ]
    for pat, currency, _ in patterns:
        for m in re.finditer(pat, low):
            val = float(m.group(1))
            max_plausible_fee = 15000.0 if currency == "INR" else 250.0
            if 0.0 < val <= max_plausible_fee:
                return val, currency, False

    # Never mark free if paid-entry structure is indicated
    if re.search(r"\b(?:per\s+(?:image|entry|section)|paid\s+entry|fee\s+applies)\b", low):
        return None, "", None

    # Only mark free when explicit unconditional free-entry wording appears
    free_match = re.search(
        r"\b(?:free\s+(?:to\s+enter|entry|submission|of\s+charge)|no\s+(?:entry\s+|submission\s+)?fee|entry\s*(?:fee)?\s*[:\-]?\s*(?:free|none))\b",
        low,
    )
    if free_match:
        after = low[free_match.end() : free_match.end() + 45]
        before = low[max(0, free_match.start() - 25) : free_match.start()]
        if not re.search(r"^\s*(?:for\s+(?:student|youth|member|under)|first\s+\d+|1\s+photo|one\s+photo|up\s+to)", after) and not re.search(
            r"(?:royalty|copyright|account|membership|register|sign\s*up)\s*$", before
        ):
            return 0.0, "", True
    return None, "", None


def parse_country(text: str) -> str:
    if not text:
        return ""
    for country in KNOWN_COUNTRIES:
        if re.search(rf"\b{re.escape(country)}\b", text, re.I):
            if country.upper() == "USA":
                return "United States"
            if country.upper() == "UK":
                return "United Kingdom"
            return country
    return ""


def parse_categories(text: str) -> list[str]:
    if not text:
        return []
    low = text.lower()
    found: list[str] = []
    for label, keywords in KNOWN_SECTIONS:
        if any(re.search(rf"\b{re.escape(k)}\b", low) for k in keywords):
            found.append(label)
    return found


def parse_prizes_awards(text: str) -> str:
    if not text:
        return ""
    low = text.lower()
    parts: list[str] = []

    cash_patterns = [
        r"(?:prize(?:\s+pool)?|award|grand\s+prize|1st\s+place|first\s+place|win|cash|totaling|worth)\s*[:\-]?\s*([\$€£₹]\s?[\d,]+(?:\.\d+)?(?:\s*[kK])?|(?:USD|EUR|GBP|INR)\s*[\d,]+)",
        r"([\$€£₹]\s?[\d,]+(?:\.\d+)?(?:\s*[kK])?|(?:USD|EUR|GBP|INR)\s*[\d,]+)\s*(?:in\s+)?(?:cash|prize|prizes|award|awards|grant)",
    ]
    for pat in cash_patterns:
        for m in re.finditer(pat, text, re.I):
            val = " ".join(m.group(1).split())
            label = f"Cash {val}"
            if label not in parts:
                parts.append(label)
                break

    if not any(p.startswith("Cash ") for p in parts):
        for m in re.finditer(r"([\$€£])\s?([\d,]+)", text):
            num = int(m.group(2).replace(",", ""))
            if num >= 250:
                parts.append(f"Cash {m.group(1)}{m.group(2)}")
                break

    for kw, label in (
        ("fiap gold", "FIAP Medals"),
        ("psa gold", "PSA Medals"),
        ("fip gold", "FIP Medals"),
        ("medals", "Medals & Ribbons"),
        ("exhibition", "Exhibition"),
        ("publication", "Publication"),
        ("trophy", "Trophy"),
        ("certificate", "Certificates"),
    ):
        if kw in low and label not in parts:
            parts.append(label)
    return ", ".join(parts[:4])


def parse_acceptance_rate(text: str, patronage: str = "", ev_type: EventType = EventType.COMPETITION) -> str:
    if text:
        m = re.search(r"(\d{1,2}(?:\.\d+)?\s*%)\s*(?:acceptance|accepted)", text, re.I)
        if m:
            return m.group(1).replace(" ", "")
    if ev_type == EventType.SALON or any(p in patronage.upper() for p in ("FIAP", "PSA", "FIP")):
        return "~18-25% (FIAP/PSA norm)"
    if ev_type in (EventType.AWARD, EventType.GRANT):
        return "~1-5% (est.)"
    return ""


def infer_event_type(title: str, text: str = "", default: EventType = EventType.COMPETITION) -> EventType:
    blob = f"{title} {text}".lower()
    if any(k in blob for k in ("salon", "fiap", "psa", "fip", "circuit")):
        return EventType.SALON
    if "exhibition" in blob or "gallery" in blob:
        return EventType.EXHIBITION
    if "grant" in blob or "fellowship" in blob or "residency" in blob:
        return EventType.GRANT
    if "award" in blob:
        return EventType.AWARD
    if "contest" in blob:
        return EventType.CONTEST
    return default


def parse_image_specs(text: str) -> ImageSpecs:
    low = text.lower()
    min_px: int | None = None
    max_mb: float | None = None
    m_px = re.search(r"(\d{3,4})\s*(?:px|pixels)", low)
    if m_px:
        min_px = int(m_px.group(1))
    m_mb = re.search(r"(\d+(?:\.\d+)?)\s*mb", low)
    if m_mb:
        max_mb = float(m_mb.group(1))
    mono_only = "monochrome only" in low or "black and white only" in low
    return ImageSpecs(
        min_long_edge_px=min_px,
        max_file_size_mb=max_mb,
        monochrome_only=mono_only,
    )
