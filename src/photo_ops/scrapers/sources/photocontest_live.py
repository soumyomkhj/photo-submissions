"""Scraper for photocontestlive.com."""

from __future__ import annotations

from photo_ops.db.models import EventType, RawEvent
from photo_ops.scrapers.base import BaseScraper
from photo_ops.scrapers.fetcher import PageFetcher


class PhotoContestLiveScraper(BaseScraper):
    name = "photocontest_live"
    base_url = "https://www.photocontestlive.com/"
    default_type = EventType.CONTEST

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        html = fetcher.get_html(self.base_url)
        return self.extract_cards_generic(
            html,
            self.base_url,
            card_selectors=[".contest", "article", ".post", ".card", "table tr"],
            fetcher=fetcher,
        )
