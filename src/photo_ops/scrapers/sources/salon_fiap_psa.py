"""Scraper for FIAP, PSA, SalonFlow, and Pixoroo international salons."""

from __future__ import annotations

from datetime import date
from urllib.parse import urljoin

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


def _myfiap_url(today_iso: str, page: int) -> str:
    return (
        "https://www.myfiap.net/patronages"
        "?field_fiap_patronage_number_value=&label=&label_1="
        "&field_salon_country_value_1=&field_profile_org_name_value="
        "&custom_category=All&custom_section=All"
        "&field_cntst_sched_closing_date_value_op=%3E%3D"
        f"&field_cntst_sched_closing_date_value%5Bvalue%5D={today_iso}"
        "&field_cntst_sched_closing_date_value%5Bmin%5D="
        "&field_cntst_sched_closing_date_value%5Bmax%5D="
        "&field_cntst_sched_exhibit_date_value_op=%3D"
        "&field_cntst_sched_exhibit_date_value%5Bvalue%5D="
        "&field_cntst_sched_exhibit_date_value%5Bmin%5D="
        "&field_cntst_sched_exhibit_date_value%5Bmax%5D="
        "&has_salon_catalog=All&has_salon_file=All"
        "&items_per_page=50"
        "&order=field_cntst_sched_closing_date&sort=asc"
        f"&page={page}"
    )


class SalonFiapPsaScraper(BaseScraper):
    name = "salon_fiap_psa"
    base_url = "https://www.myfiap.net/patronages"
    default_type = EventType.SALON

    def _scrape_myfiap_pages(self, fetcher: PageFetcher, max_pages: int = 5) -> list[RawEvent]:
        results: list[RawEvent] = []
        seen: set[str] = set()
        today_iso = date.today().isoformat()
        for page in range(max_pages):
            url = _myfiap_url(today_iso, page)
            html = fetcher.get_html(url)
            if not html:
                break
            soup = BeautifulSoup(html, "lxml")
            rows = soup.select("table.views-table tbody tr, table tbody tr")
            if not rows:
                break
            added_on_page = 0
            for tr in rows:
                tds = tr.select("td")
                if not tds:
                    continue
                row_text = " ".join(tr.get_text(" ", strip=True).split())
                link = tr.select_one("a[href^='http']") or tr.select_one("a[href]")
                if not link:
                    continue
                href = urljoin(url, (link.get("href") or "").strip())
                if not href or href in seen:
                    continue
                # Prefer non-myfiap external salon URL if present in row, else row link
                ext_link = tr.select_one("a[href^='http']:not([href*='myfiap.net'])")
                salon_url = (ext_link.get("href") or "").strip() if ext_link else href
                title = " ".join(link.get_text(" ", strip=True).split())
                if len(title) < 3 or title.startswith("http"):
                    # Fallback: use longest text cell as title
                    cell_texts = [" ".join(td.get_text(" ", strip=True).split()) for td in tds]
                    candidates = [c for c in cell_texts if len(c) > 5 and not c.startswith("http")]
                    title = candidates[0] if candidates else title
                if "patronage number" in title.lower():
                    continue

                deadline = parse_deadline(row_text)
                if deadline and deadline < "2024-01-01":
                    deadline = None
                country = parse_country(row_text)
                fee_amt, fee_cur, is_free = parse_fee(row_text)
                cats = parse_categories(row_text)
                prizes = parse_prizes_awards(row_text) or "FIAP Medals"

                seen.add(href)
                added_on_page += 1
                results.append(
                    RawEvent(
                        title=title[:200],
                        url=salon_url,
                        source_name=self.name,
                        event_type=EventType.SALON,
                        patronage="FIAP",
                        deadline=deadline,
                        entry_fee_amount=fee_amt,
                        entry_fee_currency=fee_cur,
                        is_free=is_free,
                        categories=cats,
                        country=country,
                        acceptance_rate=parse_acceptance_rate(row_text, patronage="FIAP", ev_type=EventType.SALON),
                        prizes_awards=prizes,
                        raw_snippet=row_text[:600],
                    )
                )
            if added_on_page == 0:
                break
        return results

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        results = self._scrape_myfiap_pages(fetcher, max_pages=5)
        targets = [
            ("https://psa-photo.org/page/exhibitions", "PSA"),
            ("https://salonflow.art/", "FIAP/PSA"),
            ("https://www.pixoroo.com/", "FIAP/PSA"),
        ]
        for url, patronage in targets:
            html = fetcher.get_html(url)
            results.extend(
                self.extract_cards_generic(
                    html,
                    url,
                    card_selectors=["table tr", ".salon-card", ".exhibition", "article", ".card"],
                    default_type=EventType.SALON,
                    patronage=patronage,
                    fetcher=fetcher,
                )
            )
        return results
