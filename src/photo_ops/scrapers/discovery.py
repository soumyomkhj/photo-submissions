"""Daily discovery of new photography competition, salon, and exhibition websites."""

from __future__ import annotations

from datetime import date
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

from bs4 import BeautifulSoup

from photo_ops.config import AppConfig
from photo_ops.db.models import EventType, RawEvent
from photo_ops.db.repo import PhotoOpsRepo
from photo_ops.scrapers.base import BaseScraper
from photo_ops.scrapers.date_fee_parser import (
    infer_event_type,
    parse_acceptance_rate,
    parse_categories,
    parse_country,
    parse_deadline,
    parse_fee,
    parse_image_specs,
    parse_prizes_awards,
)
from photo_ops.scrapers.fetcher import PageFetcher

KNOWN_DOMAINS = {
    "gpuphoto.com",
    "listings.psaems.org",
    "lenscratch.com",
    "photo2359.com",
    "artdeadline.com",
    "fotoclub.md",
    "winphoto.io",
    "opencalls.ai",
    "shuttercalls.com",
    "forphotographersonly.com",
    "indianphotofest.com",
    "opencall.chennaiphotobiennale.com",
    "exhibitaround.com",
    "belfastphotofestival.com",
    "dergreif.org",
    "photocontestdeadlines.com",
    "photocontestguru.com",
    "photocontest.live",
    "all-about-photo.com",
    "phmuseum.com",
    "picter.com",
    "submit.picter.com",
    "callforentries.com",
    "fip.org.in",
    "myfiap.net",
    "worldphotographyawards.org",
    "lensculture.com",
    "sipacontest.com",
    "ndaawards.com",
}

BLOCKED_DOMAINS = {
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "youtube.com",
    "linkedin.com",
    "pinterest.com",
    "wikipedia.org",
    "reddit.com",
    "tiktok.com",
    "amazon.com",
    "duckduckgo.com",
}


class _GenericDiscoveryScraper(BaseScraper):
    name = "discovered_web"
    base_url = ""
    default_type = EventType.COMPETITION

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        return []


def _extract_ddg_urls(html: str) -> list[tuple[str, str]]:
    soup = BeautifulSoup(html, "lxml")
    results: list[tuple[str, str]] = []
    for a in soup.select("a.result__a, a[href*='uddg=']"):
        href = (a.get("href") or "").strip()
        if "uddg=" in href:
            qs = parse_qs(urlparse(href).query)
            raw_u = qs.get("uddg", [""])[0]
            href = unquote(raw_u)
        if not href.startswith("http"):
            continue
        title = " ".join(a.get_text(" ", strip=True).split())
        results.append((href, title))
    return results


def discover_new_sites(
    repo: PhotoOpsRepo,
    cfg: AppConfig,
    max_candidates: int = 12,
    progress_cb: object = None,
) -> dict[str, int]:
    """Search for new photography competition/salon sites daily and scrape any valid events."""
    yr = date.today().year
    queries = [
        f'"photography competition" "call for entries" {yr} OR {yr + 1}',
        f'"international photography salon" "closing date" FIAP {yr}',
        f'"photography award" OR "photography grant" "deadline" {yr}',
    ]
    fetcher = PageFetcher(
        cache_dir=cfg.cache_path,
        timeout_seconds=cfg.scraping.timeout_seconds,
        max_retries=1,
        use_playwright_fallback=False,
    )
    scraper = _GenericDiscoveryScraper()
    seen_domains: set[str] = set(KNOWN_DOMAINS)
    for row in repo.list_discovered_sites(limit=200):
        seen_domains.add(str(row["domain"]))

    candidates: list[tuple[str, str, str]] = []
    try:
        for q in queries:
            search_url = f"https://html.duckduckgo.com/html/?q={quote_plus(q)}"
            html = fetcher.get_html(search_url)
            if not html:
                continue
            for url, title in _extract_ddg_urls(html):
                domain = urlparse(url).netloc.lower().removeprefix("www.")
                if not domain or domain in seen_domains:
                    continue
                if any(b in domain for b in BLOCKED_DOMAINS):
                    continue
                seen_domains.add(domain)
                candidates.append((url, domain, title))
                if len(candidates) >= max_candidates:
                    break
            if len(candidates) >= max_candidates:
                break

        sites_checked = 0
        sites_active = 0
        events_created = 0

        for url, domain, title in candidates:
            sites_checked += 1
            if callable(progress_cb):
                progress_cb(f"Discovery: probing {domain}...")
            page_html = fetcher.get_html(url)
            if not page_html:
                repo.upsert_discovered_site(url, domain, title, status="unreachable", events_found=0)
                continue

            extracted = scraper.extract_cards_generic(
                page_html,
                url,
                card_selectors=[
                    "article",
                    ".contest",
                    ".competition",
                    ".open-call",
                    ".grant",
                    ".card",
                ],
                enrich_details=False,
            )

            # If no card list, check if the page itself is a single competition/call page
            if not extracted:
                soup = BeautifulSoup(page_html, "lxml")
                page_text = " ".join(soup.get_text(" ", strip=True).split())[:4000]
                page_title = title or (soup.title.get_text(" ", strip=True) if soup.title else domain)
                dl = parse_deadline(page_text)
                if dl and any(k in page_text.lower() for k in ("photo", "photography", "entry", "submit", "deadline")):
                    fee_amt, fee_cur, is_free = parse_fee(page_text)
                    ev_type = infer_event_type(page_title, page_text, default=EventType.COMPETITION)
                    extracted = [
                        RawEvent(
                            title=page_title[:160],
                            url=url,
                            source_name="discovered_web",
                            event_type=ev_type,
                            deadline=dl,
                            entry_fee_amount=fee_amt,
                            entry_fee_currency=fee_cur,
                            is_free=is_free,
                            categories=parse_categories(page_text),
                            image_specs=parse_image_specs(page_text),
                            country=parse_country(page_text),
                            acceptance_rate=parse_acceptance_rate(page_text, ev_type=ev_type),
                            prizes_awards=parse_prizes_awards(page_text),
                            raw_snippet=page_text[:300],
                        )
                    ]

            for ev in extracted:
                ev.source_name = "discovered_web"
                _, is_new = repo.upsert_event(ev)
                if is_new:
                    events_created += 1

            status = "active" if extracted else "candidate"
            if extracted:
                sites_active += 1
            repo.upsert_discovered_site(
                url=url,
                domain=domain,
                title=title,
                status=status,
                events_found=len(extracted),
            )
    finally:
        fetcher.close()

    return {
        "sites_checked": sites_checked if "sites_checked" in locals() else 0,
        "sites_active": sites_active if "sites_active" in locals() else 0,
        "events_created": events_created if "events_created" in locals() else 0,
    }


def add_and_probe_site(repo: PhotoOpsRepo, cfg: AppConfig, url: str) -> dict[str, object]:
    """Add a user-provided website URL to discovered_sites and extract any events."""
    clean_url = url.strip()
    if not clean_url.startswith(("http://", "https://")):
        clean_url = "https://" + clean_url
    domain = urlparse(clean_url).netloc.lower().removeprefix("www.")
    if not domain:
        raise ValueError("Invalid website URL")

    fetcher = PageFetcher(
        cache_dir=cfg.cache_path,
        timeout_seconds=cfg.scraping.timeout_seconds,
        max_retries=1,
        use_playwright_fallback=cfg.scraping.use_playwright_fallback,
    )
    scraper = _GenericDiscoveryScraper()
    events_found = 0
    page_title = domain
    try:
        html = fetcher.get_html(clean_url)
        if html:
            soup = BeautifulSoup(html, "lxml")
            if soup.title:
                page_title = soup.title.get_text(" ", strip=True)[:120] or domain
            extracted = scraper.extract_cards_generic(
                html,
                clean_url,
                card_selectors=[
                    "article",
                    ".contest",
                    ".competition",
                    ".open-call",
                    ".grant",
                    ".card",
                    "tr",
                    "a[href*='/post/']",
                    "a[href*='/contest']",
                    "a[href*='/grant']",
                    "a[href*='/call']",
                ],
                enrich_details=False,
            )
            for ev in extracted:
                ev.source_name = f"site:{domain}"
                repo.upsert_event(ev)
            events_found = len(extracted)
    finally:
        fetcher.close()

    repo.upsert_discovered_site(
        url=clean_url,
        domain=domain,
        title=page_title,
        status="custom" if events_found == 0 else "active",
        events_found=events_found,
    )
    return {"url": clean_url, "domain": domain, "events_found": events_found}
