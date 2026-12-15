"""Scraper for all-about-photo.com contests and exhibitions."""

from __future__ import annotations

from photo_ops.db.models import EventType, RawEvent
from photo_ops.scrapers.base import BaseScraper
from photo_ops.scrapers.fetcher import PageFetcher


class AllAboutPhotoScraper(BaseScraper):
    name = "all_about_photo"
    base_url = "https://www.all-about-photo.com/photo-contests/"
    default_type = EventType.AWARD

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        urls = [
            "https://www.all-about-photo.com/photo-contests/",
            "https://www.all-about-photo.com/photography-exhibitions/",
        ]
        results: list[RawEvent] = []
        for url in urls:
            html = fetcher.get_html(url)
            if not html or len(html) < 500:
                html = fetcher.get_html(url, force_browser=True)
            ev_type = EventType.EXHIBITION if "exhibitions" in url else EventType.AWARD
            results.extend(
                self.extract_cards_generic(
                    html,
                    url,
                    card_selectors=[".contest-box", ".exhibition-box", ".card", "article", "a[href*='contest']"],
                    default_type=ev_type,
                    fetcher=fetcher,
                )
            )
        return results
