"""Scraper for Global Photographic Union (GPU) salons."""

from __future__ import annotations

import re
from datetime import date

from bs4 import BeautifulSoup

from photo_ops.db.models import EventType, RawEvent
from photo_ops.scrapers.base import BaseScraper
from photo_ops.scrapers.date_fee_parser import (
    parse_acceptance_rate,
    parse_categories,
    parse_country,
    parse_deadline,
    parse_fee,
    parse_prizes_awards,
)
from photo_ops.scrapers.fetcher import PageFetcher


class GpuSalonsScraper(BaseScraper):
    name = "gpu_salons"
    base_url = "https://www.gpuphoto.com/salons/"
    default_type = EventType.SALON

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        html = fetcher.get_html(self.base_url)
        if not html or len(html) < 500:
            html = fetcher.get_html(self.base_url, force_browser=True)
        if not html:
            return []

        events = self.extract_cards_generic(
            html,
            self.base_url,
            card_selectors=["table tbody tr", ".salon-item", ".card", "article", ".views-row"],
            default_type=EventType.SALON,
            patronage="GPU",
            fetcher=fetcher,
        )
        today_iso = date.today().isoformat()
        filtered: list[RawEvent] = []
        soup = BeautifulSoup(html, "lxml")
        for ev in events:
            if ev.deadline and ev.deadline < today_iso:
                continue
            m = re.search(r"\bGPU\s*[-/]?\s*L?\s*\d{4}[-/]\d+\b", ev.raw_snippet, re.I)
            if m:
                ev.patronage_id = m.group(0).upper()
            ev.patronage = "GPU"
            ev.prizes_awards = ev.prizes_awards or "GPU Medals"
            ev.acceptance_rate = ev.acceptance_rate or parse_acceptance_rate("", patronage="GPU", ev_type=EventType.SALON)
            filtered.append(ev)
        return filtered
