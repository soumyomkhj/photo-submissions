"""Scraper for picter.com contests and festivals."""

from __future__ import annotations

from photo_ops.db.models import EventType, RawEvent
from photo_ops.scrapers.base import BaseScraper
from photo_ops.scrapers.fetcher import PageFetcher


class PicterScraper(BaseScraper):
    name = "picter"
    base_url = "https://submit.picter.com/"
    default_type = EventType.COMPETITION

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        html = fetcher.get_html(self.base_url, force_browser=True)
        return self.extract_cards_generic(
            html,
            self.base_url,
            card_selectors=["[class*='ContestCard']", "[class*='contest']", "article", ".card", "a[href*='/contests/']"],
            fetcher=fetcher,
        )
