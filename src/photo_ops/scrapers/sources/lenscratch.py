"""Scraper for LENSCRATCH Calls for Entry table (filtering out expired rows)."""

from __future__ import annotations

from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from photo_ops.db.models import EventType, RawEvent
from photo_ops.scrapers.base import BaseScraper
from photo_ops.scrapers.date_fee_parser import (
    infer_event_type,
    parse_acceptance_rate,
    parse_categories,
    parse_country,
    parse_deadline,
    parse_fee,
    parse_prizes_awards,
)
from photo_ops.scrapers.fetcher import PageFetcher


class LenscratchScraper(BaseScraper):
    name = "lenscratch"
    base_url = "https://lenscratch.com/resources/callsforentry/"
    default_type = EventType.EXHIBITION

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        html = fetcher.get_html(self.base_url)
        if not html:
            return []
        soup = BeautifulSoup(html, "lxml")
        today_iso = date.today().isoformat()
        results: list[RawEvent] = []
        seen: set[str] = set()

        for tr in soup.select("table tr"):
            tds = tr.select("td")
            if len(tds) < 2:
                continue
            row_text = " ".join(tr.get_text(" ", strip=True).split())
            deadline = parse_deadline(row_text)
            if deadline and deadline < today_iso:
                continue
            link = tr.select_one("a[href]")
            if not link:
                continue
            href = urljoin(self.base_url, (link.get("href") or "").strip())
            if not href or href in seen or href.rstrip("/") == self.base_url.rstrip("/"):
                continue
            title = " ".join(link.get_text(" ", strip=True).split())
            if len(title) < 4:
                title = " ".join(tds[0].get_text(" ", strip=True).split())
            if len(title) < 4:
                continue

            seen.add(href)
            fee_amt, fee_cur, is_free = parse_fee(row_text)
            ev_type = infer_event_type(title, row_text, default=EventType.EXHIBITION)
            results.append(
                RawEvent(
                    title=title[:200],
                    url=href,
                    source_name=self.name,
                    event_type=ev_type,
                    deadline=deadline,
                    entry_fee_amount=fee_amt,
                    entry_fee_currency=fee_cur,
                    is_free=is_free,
                    categories=parse_categories(row_text),
                    country=parse_country(row_text),
                    acceptance_rate=parse_acceptance_rate(row_text, ev_type=ev_type),
                    prizes_awards=parse_prizes_awards(row_text),
                    raw_snippet=row_text[:600],
                )
            )
        return results
