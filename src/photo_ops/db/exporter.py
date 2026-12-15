"""Markdown catalog exporter for human browsing."""

from __future__ import annotations

from pathlib import Path

from photo_ops.db.models import EventRecord, EventType
from photo_ops.db.repo import PhotoOpsRepo


def _fee_label(ev: EventRecord) -> str:
    if ev.is_free:
        return "Free"
    if ev.entry_fee_amount is not None:
        return f"{ev.entry_fee_amount:g} {ev.entry_fee_currency}".strip()
    return "Check site"


def export_catalog(repo: PhotoOpsRepo, catalog_dir: Path) -> None:
    catalog_dir.mkdir(parents=True, exist_ok=True)
    events = repo.list_events(limit=2000)
    salons = [e for e in events if e.event_type == EventType.SALON]
    other_events = [e for e in events if e.event_type != EventType.SALON]

    # 1. catalog/events.md
    lines = [
        "# Photography Competitions, Contests, Awards & Exhibitions",
        "",
        f"Total non-salon events: **{len(other_events)}** (Salons are in `salons.md`).",
        "",
        "| Deadline | Title | Type | Country | Fee | Prizes / Awards | Avg Acceptance | Categories | Source | Link |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for ev in other_events:
        cats = ", ".join(ev.categories[:4]) if ev.categories else "-"
        lines.append(
            f"| {ev.deadline or 'TBD'} | {ev.title} | {ev.event_type.value} | "
            f"{ev.country or '-'} | {_fee_label(ev)} | {ev.prizes_awards or '-'} | "
            f"{ev.acceptance_rate or '-'} | {cats} | {ev.source_name} | [Open]({ev.url}) |"
        )
    (catalog_dir / "events.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 2. catalog/salons.md
    slines = [
        "# Photography Salons (FIAP / PSA / FIP)",
        "",
        f"Total salons: **{len(salons)}**",
        "",
        "| Deadline | Title | Patronage | Country | Fee | Prizes / Awards | Avg Acceptance | Sections | Link |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for ev in salons:
        cats = ", ".join(ev.categories[:4]) if ev.categories else "-"
        pat = ev.patronage or ev.patronage_id or "-"
        slines.append(
            f"| {ev.deadline or 'TBD'} | {ev.title} | {pat} | {ev.country or '-'} | "
            f"{_fee_label(ev)} | {ev.prizes_awards or '-'} | {ev.acceptance_rate or '-'} | "
            f"{cats} | [Open]({ev.url}) |"
        )
    (catalog_dir / "salons.md").write_text("\n".join(slines) + "\n", encoding="utf-8")

    # 3. catalog/archive.md
    photos = repo.list_photos()
    plines = [
        "# Indexed Photo Archive",
        "",
        f"Total indexed photos: **{len(photos)}**",
        "",
        "| ID | Filename | Dimensions | Mode | Genre | Tags | Quality |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for p in photos:
        mode = "BW" if p.is_monochrome else "Color"
        tags = ", ".join(p.tags[:6]) if p.tags else "-"
        plines.append(
            f"| {p.id} | {p.filename} | {p.width}x{p.height} ({p.orientation}) | "
            f"{mode} | {p.genre or '-'} | {tags} | {p.quality_score:.1f} |"
        )
    (catalog_dir / "archive.md").write_text("\n".join(plines) + "\n", encoding="utf-8")

    # 4. catalog/submissions.md
    subs = repo.list_submissions()
    sub_lines = [
        "# Submissions Ledger",
        "",
        f"Total submissions: **{len(subs)}**",
        "",
        "| Date | Event | Photo | Category | Fee | Outcome | Ref |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in subs:
        sub_lines.append(
            f"| {s['submitted_at']} | {s['event_title']} | {s['photo_filename']} | "
            f"{s['category']} | {s['fee_paid']} | {s['outcome']} | {s['confirmation_ref'] or '-'} |"
        )
    (catalog_dir / "submissions.md").write_text("\n".join(sub_lines) + "\n", encoding="utf-8")


def export_pages(repo: PhotoOpsRepo, docs_dir: Path) -> None:
    """Export static GitHub Pages site (docs/index.html + docs/data.json) without any images."""
    import json
    import shutil

    docs_dir.mkdir(parents=True, exist_ok=True)
    html_src = Path(__file__).resolve().parents[1] / "web" / "index.html"
    shutil.copy2(html_src, docs_dir / "index.html")

    events = [e.model_dump(mode="json") for e in repo.list_events(limit=2000)]
    discovered_sites = repo.list_discovered_sites(limit=200)
    submissions = [
        {
            "submitted_at": s["submitted_at"],
            "event_title": s["event_title"],
            "photo_filename": "(local archive)",
            "category": s["category"],
            "fee_paid": s["fee_paid"],
            "outcome": s["outcome"],
            "confirmation_ref": s["confirmation_ref"],
        }
        for s in repo.list_submissions()
    ]
    payload = {
        "events": events,
        "discovered_sites": discovered_sites,
        "submissions": submissions,
        "profiles": [],
        "photos": [],
        "selections": [],
    }
    (docs_dir / "data.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
