"""Orchestrates all enabled scrapers and merges events into SQLite."""

from __future__ import annotations

from datetime import datetime, timezone

from photo_ops.config import AppConfig
from photo_ops.db.repo import PhotoOpsRepo, normalize_url
from photo_ops.scrapers.fetcher import PageFetcher
from photo_ops.scrapers.sources import SCRAPER_REGISTRY


def run_all_scrapers(
    repo: PhotoOpsRepo,
    cfg: AppConfig,
    only_source: str | None = None,
    progress_cb: object = None,
) -> list[dict[str, object]]:
    fetcher = PageFetcher(
        cache_dir=cfg.cache_path,
        timeout_seconds=cfg.scraping.timeout_seconds,
        max_retries=cfg.scraping.max_retries,
        use_playwright_fallback=cfg.scraping.use_playwright_fallback,
    )
    summary: list[dict[str, object]] = []
    try:
        for name, cls in SCRAPER_REGISTRY.items():
            if only_source and name != only_source:
                continue
            if not only_source and not cfg.scraping.sources.get(name, True):
                continue

            if callable(progress_cb):
                progress_cb(f"Scraping {name}...")
            started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            scraper = cls()
            found = 0
            created = 0
            updated = 0
            deadline_changed = 0
            err = ""
            try:
                events = scraper.scrape(fetcher)
                found = len(events)
                for ev in events:
                    prev = repo.conn.execute(
                        "SELECT deadline FROM events WHERE normalized_url = ?",
                        (normalize_url(ev.url),),
                    ).fetchone()
                    _, is_new = repo.upsert_event(ev)
                    if is_new:
                        created += 1
                    else:
                        updated += 1
                        if prev and ev.deadline and prev["deadline"] and prev["deadline"] != ev.deadline:
                            deadline_changed += 1
            except Exception as exc:
                err = str(exc)

            repo.log_scrape_run(name, started, found, created, updated, err)
            if callable(progress_cb):
                note = f"{name}: {found} found ({created} new, {updated} updated"
                if deadline_changed:
                    note += f", {deadline_changed} deadline changed"
                note += ")"
                if err:
                    note += f" [error: {err}]"
                progress_cb(note)
            summary.append(
                {
                    "source": name,
                    "found": found,
                    "created": created,
                    "updated": updated,
                    "error": err,
                }
            )
    finally:
        fetcher.close()
    return summary
