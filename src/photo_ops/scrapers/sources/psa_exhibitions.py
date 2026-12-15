"""Scraper for official PSA Exhibitions List (listings.psaems.org)."""

from __future__ import annotations

import re
from datetime import date

from photo_ops.db.models import EventType, RawEvent
from photo_ops.scrapers.base import BaseScraper
from photo_ops.scrapers.date_fee_parser import parse_acceptance_rate
from photo_ops.scrapers.fetcher import PageFetcher


class PsaExhibitionsScraper(BaseScraper):
    name = "psa_exhibitions"
    base_url = "https://listings.psaems.org/"
    default_type = EventType.SALON

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        html = fetcher.get_html(self.base_url)
        if not html or len(html) < 800:
            html = fetcher.get_html(self.base_url, force_browser=True)
        if not html:
            return []

        events = self.extract_cards_generic(
            html,
            self.base_url,
            card_selectors=["table tbody tr", ".exhibition-row", ".card", "article"],
            default_type=EventType.SALON,
            patronage="PSA",
            fetcher=fetcher,
        )
        today_iso = date.today().isoformat()
        results: list[RawEvent] = []
        for ev in events:
            if ev.deadline and ev.deadline < today_iso:
                continue
            m = re.search(r"\bPSA\s*[-/]?\s*\d{4}[-/]\d+\b", ev.raw_snippet, re.I)
            if m:
                ev.patronage_id = m.group(0).upper()
            ev.patronage = "PSA"
            ev.prizes_awards = ev.prizes_awards or "PSA Medals"
            ev.acceptance_rate = ev.acceptance_rate or parse_acceptance_rate("", patronage="PSA", ev_type=EventType.SALON)
            results.append(ev)
        return results
