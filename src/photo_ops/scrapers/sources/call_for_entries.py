"""Scraper for callforentries.com."""

from __future__ import annotations

from photo_ops.db.models import EventType, RawEvent
from photo_ops.scrapers.base import BaseScraper
from photo_ops.scrapers.fetcher import PageFetcher


class CallForEntriesScraper(BaseScraper):
    name = "call_for_entries"
    base_url = "https://www.callforentries.com/category/photography/"
    default_type = EventType.EXHIBITION

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        html = fetcher.get_html(self.base_url)
        return self.extract_cards_generic(
            html,
            self.base_url,
            card_selectors=[".entry-card", "article", ".post", ".call-item", ".listing", "a[href*='/call']"],
            fetcher=fetcher,
        )
