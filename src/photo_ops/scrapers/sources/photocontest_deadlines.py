"""Scraper for photocontestdeadlines.com."""

from __future__ import annotations

from photo_ops.db.models import EventType, RawEvent
from photo_ops.scrapers.base import BaseScraper
from photo_ops.scrapers.fetcher import PageFetcher


class PhotoContestDeadlinesScraper(BaseScraper):
    name = "photocontest_deadlines"
    base_url = "https://photocontestdeadlines.com/all-photo-competitions/"
    default_type = EventType.CONTEST

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        urls = [
            "https://photocontestdeadlines.com/all-photo-competitions/",
            "https://photocontestdeadlines.com/photo-contests-closing-soon/",
        ]
        results: list[RawEvent] = []
        seen: set[str] = set()
        for url in urls:
            html = fetcher.get_html(url)
            events = self.extract_cards_generic(
                html,
                url,
                card_selectors=["article", ".contest-item", "a[href*='/photo-contest-list/']"],
                fetcher=fetcher,
            )
            for ev in events:
                if ev.url.rstrip("/").endswith("/photo-contest-list") or ev.url in seen:
                    continue
                seen.add(ev.url)
                results.append(ev)
        return results
