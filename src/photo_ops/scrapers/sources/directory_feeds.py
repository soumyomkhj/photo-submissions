"""Parameterized scrapers for ArtDeadline, Fotoclub.md, WinPhoto, opencalls.ai, ShutterCalls, and Organizer Watch pages."""

from __future__ import annotations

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
    parse_image_specs,
    parse_prizes_awards,
)
from photo_ops.scrapers.fetcher import PageFetcher


class _ConfiguredDirectoryScraper(BaseScraper):
    """Shared card/table scraper configured per directory."""

    selectors: list[str] = ["article", ".card", "tr"]
    use_browser: bool = False

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        html = fetcher.get_html(self.base_url, force_browser=self.use_browser)
        if not html or len(html) < 500:
            html = fetcher.get_html(self.base_url, force_browser=True)
        return self.extract_cards_generic(
            html,
            self.base_url,
            card_selectors=self.selectors,
            fetcher=fetcher,
        )


class ArtDeadlineScraper(_ConfiguredDirectoryScraper):
    name = "artdeadline"
    base_url = "https://artdeadline.com/ops-category/cats-photo/"
    default_type = EventType.EXHIBITION
    selectors = ["article", ".listing", ".entry", ".post"]


class FotoclubMdScraper(_ConfiguredDirectoryScraper):
    name = "fotoclub_md"
    base_url = "https://fotoclub.md/en/contests"
    default_type = EventType.SALON
    selectors = [".contest-card", ".card", "article", "a[href*='/contests/']"]


class WinPhotoScraper(_ConfiguredDirectoryScraper):
    name = "winphoto"
    base_url = "https://winphoto.io/photo-contests/open"
    default_type = EventType.COMPETITION
    selectors = ["article", ".contest-card", ".card", "a[href*='/photo-contests/']"]


class OpenCallsAiScraper(_ConfiguredDirectoryScraper):
    name = "opencalls_ai"
    base_url = "https://opencalls.ai/photography"
    default_type = EventType.EXHIBITION
    selectors = ["article", "[class*='card']", "a[href*='/photography/']", "a[href*='/calls/']"]
    use_browser = True


class ShutterCallsScraper(_ConfiguredDirectoryScraper):
    name = "shuttercalls"
    base_url = "https://www.shuttercalls.com/"
    default_type = EventType.AWARD
    selectors = ["article", ".card", ".call-card", "a[href*='/call']"]


class ForPhotographersOnlyScraper(_ConfiguredDirectoryScraper):
    name = "for_photographers_only"
    base_url = "https://www.forphotographersonly.com/"
    default_type = EventType.COMPETITION
    selectors = ["a[href*='/post/']", "article", "[class*='post']", "[class*='card']"]
    use_browser = True


class OrganizerWatchScraper(BaseScraper):
    """Direct organizer pages to watch: IPF, Chennai Photo Biennale, Exhibit Around, Belfast, Der Greif."""

    name = "organizer_watches"
    base_url = "https://www.indianphotofest.com/opencall"
    default_type = EventType.EXHIBITION

    WATCH_TARGETS = [
        ("Indian Photo Festival Open Call", "https://www.indianphotofest.com/opencall", EventType.EXHIBITION, "India", "Indian Photo Festival"),
        ("Indian Photo Festival Grant", "https://www.indianphotofest.com/grant", EventType.GRANT, "India", "Indian Photo Festival"),
        ("Chennai Photo Biennale Open Call", "https://opencall.chennaiphotobiennale.com/", EventType.EXHIBITION, "India", "Chennai Photo Biennale"),
        ("Exhibit Around Open Calls", "https://www.exhibitaround.com/en/open-calls/", EventType.EXHIBITION, "Italy", "Exhibit Around"),
        ("Belfast Photo Festival Open Submission", "https://www.belfastphotofestival.com/open-submission-2027", EventType.EXHIBITION, "United Kingdom", "Belfast Photo Festival"),
        ("Der Greif Open Calls", "https://dergreif.org/open-call/", EventType.EXHIBITION, "Germany", "Der Greif"),
    ]

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        results: list[RawEvent] = []
        for title, url, default_type, default_country, organizer in self.WATCH_TARGETS:
            html = fetcher.get_html(url)
            if not html:
                continue
            soup = BeautifulSoup(html, "lxml")
            text = " ".join(soup.get_text(" ", strip=True).split())[:5000]
            if not text:
                continue
            low = text.lower()
            # Skip clearly closed single-edition pages unless they also list an upcoming deadline
            dl = parse_deadline(text)
            if "submissions are closed" in low and not dl:
                continue
            fee_amt, fee_cur, is_free = parse_fee(text)
            ev_type = infer_event_type(title, text, default=default_type)
            results.append(
                RawEvent(
                    title=title,
                    url=url,
                    source_name=self.name,
                    organizer=organizer,
                    event_type=ev_type,
                    deadline=dl,
                    entry_fee_amount=fee_amt,
                    entry_fee_currency=fee_cur,
                    is_free=is_free,
                    categories=parse_categories(text),
                    image_specs=parse_image_specs(text),
                    country=parse_country(text) or default_country,
                    acceptance_rate=parse_acceptance_rate(text, ev_type=ev_type),
                    prizes_awards=parse_prizes_awards(text),
                    raw_snippet=text[:600],
                )
            )
        return results
