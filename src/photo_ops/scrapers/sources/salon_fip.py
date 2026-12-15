"""Scraper for Federation of Indian Photography (FIP) salons."""

from __future__ import annotations

from photo_ops.db.models import EventType, RawEvent
from photo_ops.scrapers.base import BaseScraper
from photo_ops.scrapers.fetcher import PageFetcher


class SalonFipScraper(BaseScraper):
    name = "salon_fip"
    base_url = "https://www.fip.org.in/"
    default_type = EventType.SALON

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        urls = [
            "https://www.fip.org.in/",
            "https://fiap.net.in/salons",
        ]
        results: list[RawEvent] = []
        for url in urls:
            html = fetcher.get_html(url)
            results.extend(
                self.extract_cards_generic(
                    html,
                    url,
                    card_selectors=["table tr", ".salon-item", ".card", "article"],
                    default_type=EventType.SALON,
                    patronage="FIP",
                    fetcher=fetcher,
                )
            )
        return results
