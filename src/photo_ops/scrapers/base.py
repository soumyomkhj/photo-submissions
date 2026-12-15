"""Base scraper interface and shared HTML extraction + detail enrichment helpers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from photo_ops.db.models import EventType, RawEvent
from photo_ops.scrapers.date_fee_parser import (
    infer_event_type,
    parse_acceptance_rate,
    parse_categories,
    parse_country,
    parse_deadline,
    parse_fee,
    parse_image_specs,
    parse_prizes_awards,
)
from photo_ops.scrapers.fetcher import PageFetcher


class BaseScraper(ABC):
    name: str = "base"
    base_url: str = ""
    default_type: EventType = EventType.COMPETITION

    @abstractmethod
    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        """Fetch and parse all available events from this source."""

    def extract_cards_generic(
        self,
        html: str,
        page_url: str,
        card_selectors: list[str],
        default_type: EventType | None = None,
        patronage: str = "",
        enrich_details: bool = True,
        max_detail_fetches: int = 12,
        fetcher: PageFetcher | None = None,
    ) -> list[RawEvent]:
        """Generic BeautifulSoup card/link extractor with optional detail-page enrichment."""
        if not html:
            return []
        soup = BeautifulSoup(html, "lxml")
        events: list[RawEvent] = []
        seen_urls: set[str] = set()
        ev_type = default_type or self.default_type

        nodes = []
        for sel in card_selectors:
            found = soup.select(sel)
            if found:
                nodes = found
                break

        if not nodes:
            nodes = soup.select("article, .contest, .competition, .event, .listing, tr")

        detail_fetches = 0
        for node in nodes:
            link = node if (node.name == "a" and node.get("href")) else node.select_one("a[href]")
            if not link:
                continue
            href = (link.get("href") or "").strip()
            if not href or href.startswith("#") or href.startswith("mailto:") or href.startswith("javascript:"):
                continue
            full_url = urljoin(page_url, href)
            if full_url.rstrip("/") == page_url.rstrip("/") or full_url in seen_urls:
                continue

            heading = node.select_one("h1, h2, h3, h4, .title, .name") or link
            title = " ".join(heading.get_text(" ", strip=True).split())
            if len(title) < 4:
                continue

            text = " ".join(node.get_text(" ", strip=True).split())
            inferred = infer_event_type(title, text, default=ev_type)
            deadline = parse_deadline(text)
            fee_amt, fee_cur, is_free = parse_fee(text)
            specs = parse_image_specs(text)
            country = parse_country(f"{title} {text}")
            categories = parse_categories(f"{title} {text}")
            prizes = parse_prizes_awards(text)
            acc_rate = parse_acceptance_rate(text, patronage=patronage, ev_type=inferred)

            # Enrich from detail page if key fields are missing
            if (
                enrich_details
                and fetcher is not None
                and detail_fetches < max_detail_fetches
                and (not deadline or fee_amt is None or not country or not categories or not prizes)
                and full_url != page_url
            ):
                detail_fetches += 1
                d_html = fetcher.get_html(full_url, use_cache=True)
                if d_html:
                    d_soup = BeautifulSoup(d_html, "lxml")
                    d_text = " ".join(d_soup.get_text(" ", strip=True).split())[:6000]
                    deadline = deadline or parse_deadline(d_text)
                    if fee_amt is None:
                        fee_amt, fee_cur, is_free = parse_fee(d_text)
                    if not country:
                        country = parse_country(d_text)
                    if not categories:
                        categories = parse_categories(d_text)
                    if not prizes:
                        prizes = parse_prizes_awards(d_text)
                    if not acc_rate:
                        acc_rate = parse_acceptance_rate(d_text, patronage=patronage, ev_type=inferred)
                    if specs.min_long_edge_px is None:
                        specs = parse_image_specs(d_text)

            seen_urls.add(full_url)
            events.append(
                RawEvent(
                    title=title[:200],
                    url=full_url,
                    source_name=self.name,
                    event_type=inferred,
                    patronage=patronage,
                    deadline=deadline,
                    entry_fee_amount=fee_amt,
                    entry_fee_currency=fee_cur,
                    is_free=is_free,
                    categories=categories,
                    image_specs=specs,
                    country=country,
                    acceptance_rate=acc_rate,
                    prizes_awards=prizes,
                    raw_snippet=text[:600],
                )
            )
        return events
