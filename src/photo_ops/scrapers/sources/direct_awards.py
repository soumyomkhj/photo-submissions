"""Scraper for flagship annual photography awards (SWPA, WPP, FAPA, RPS)."""

from __future__ import annotations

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

FLAGSHIP_AWARDS = [
    (
        "Sony World Photography Awards",
        "https://www.worldphoto.org/sony-world-photography-awards",
        EventType.AWARD,
        "World Photography Organisation",
    ),
    (
        "World Press Photo Contest",
        "https://www.worldpressphoto.org/contest",
        EventType.CONTEST,
        "World Press Photo Foundation",
    ),
    (
        "Fine Art Photography Awards",
        "https://fineartphotoawards.com/",
        EventType.AWARD,
        "FAPA",
    ),
    (
        "RPS International Photography Exhibition",
        "https://rps.org/opportunities/international-photography-exhibition/",
        EventType.EXHIBITION,
        "Royal Photographic Society",
    ),
]


class DirectAwardsScraper(BaseScraper):
    name = "direct_awards"
    base_url = "https://www.worldphoto.org/"
    default_type = EventType.AWARD

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        results: list[RawEvent] = []
        for title, url, ev_type, organizer in FLAGSHIP_AWARDS:
            html = fetcher.get_html(url)
            text = ""
            if html:
                soup = BeautifulSoup(html, "lxml")
                text = " ".join(soup.get_text(" ", strip=True).split())[:3000]
            deadline = parse_deadline(text)
            fee_amt, fee_cur, is_free = parse_fee(text)
            results.append(
                RawEvent(
                    title=title,
                    url=url,
                    source_name=self.name,
                    organizer=organizer,
                    event_type=ev_type,
                    deadline=deadline,
                    entry_fee_amount=fee_amt,
                    entry_fee_currency=fee_cur,
                    is_free=is_free,
                    categories=parse_categories(text),
                    country=parse_country(text) or "International",
                    acceptance_rate=parse_acceptance_rate(text, ev_type=ev_type),
                    prizes_awards=parse_prizes_awards(text),
                    raw_snippet=text[:600],
                )
            )
        return results
