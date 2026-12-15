"""Scraper for photocontestguru.com."""

from __future__ import annotations

from photo_ops.db.models import EventType, RawEvent
from photo_ops.scrapers.base import BaseScraper
from photo_ops.scrapers.fetcher import PageFetcher


class PhotoContestGuruScraper(BaseScraper):
    name = "photocontest_guru"
    base_url = "https://photocontestguru.com/all-contests/"
    default_type = EventType.CONTEST

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        urls = [
            "https://photocontestguru.com/all-contests/",
            "https://photocontestguru.com/closing-soon/",
        ]
        results: list[RawEvent] = []
        seen: set[str] = set()
        for url in urls:
            html = fetcher.get_html(url)
            events = self.extract_cards_generic(
                html,
                url,
                card_selectors=["article", ".contest-card", ".views-row", "a[href*='/contest']"],
                fetcher=fetcher,
            )
            for ev in events:
                if ev.url in seen:
                    continue
                seen.add(ev.url)
                results.append(ev)
        return results
