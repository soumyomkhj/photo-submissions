"""Scraper for Photo2359 opportunities."""

from __future__ import annotations

from photo_ops.db.models import EventType, RawEvent
from photo_ops.scrapers.base import BaseScraper
from photo_ops.scrapers.fetcher import PageFetcher


class Photo2359Scraper(BaseScraper):
    name = "photo2359"
    base_url = "https://www.photo2359.com/opportunities"
    default_type = EventType.COMPETITION

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        html = fetcher.get_html(self.base_url)
        if not html or len(html) < 800:
            html = fetcher.get_html(self.base_url, force_browser=True)
        return self.extract_cards_generic(
            html,
            self.base_url,
            card_selectors=[
                "article",
                "[class*='opportunity']",
                "[class*='card']",
                "a[href*='/opportunities/']",
                "tr",
            ],
            fetcher=fetcher,
        )
