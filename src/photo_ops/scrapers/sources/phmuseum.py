"""Scraper for phmuseum.com grants and open calls."""

from __future__ import annotations

from photo_ops.db.models import EventType, RawEvent
from photo_ops.scrapers.base import BaseScraper
from photo_ops.scrapers.fetcher import PageFetcher


class PhMuseumScraper(BaseScraper):
    name = "phmuseum"
    base_url = "https://phmuseum.com/grants"
    default_type = EventType.GRANT

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        urls = [
            ("https://phmuseum.com/grants", EventType.GRANT, "a[href*='/grants/']"),
            ("https://phmuseum.com/events", EventType.EXHIBITION, "a[href*='/events/']"),
        ]
        results: list[RawEvent] = []
        seen: set[str] = set()
        for url, ev_type, sel in urls:
            html = fetcher.get_html(url)
            events = self.extract_cards_generic(
                html,
                url,
                card_selectors=[sel, "[class*='Grant']", "[class*='card']", "article"],
                default_type=ev_type,
                fetcher=fetcher,
            )
            for ev in events:
                if ev.url in seen:
                    continue
                seen.add(ev.url)
                results.append(ev)
        return results
