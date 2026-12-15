"""Automated tests for photo_ops."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from photo_ops.archive.indexer import index_archive_dirs
from photo_ops.db.models import EventType, ImageSpecs, RawEvent, SubmissionRecord
from photo_ops.db.repo import PhotoOpsRepo
from photo_ops.scrapers.base import BaseScraper
from photo_ops.scrapers.date_fee_parser import parse_deadline, parse_fee, parse_image_specs
from photo_ops.scrapers.fetcher import PageFetcher
from photo_ops.selector.matcher import match_all_events


def test_parsers() -> None:
    assert parse_deadline("Closing date: December 31, 2026") == "2026-12-31"
    assert parse_deadline("Deadline: 15 Jan 2027") == "2027-01-15"
    assert parse_fee("Entry fee: Free to enter") == (0.0, "", True)
    assert parse_fee("Early bird $25 per image") == (25.0, "USD", False)
    specs = parse_image_specs("Minimum 3000 px on long edge, max 5 MB, monochrome only")
    assert specs.min_long_edge_px == 3000
    assert specs.max_file_size_mb == 5.0
    assert specs.monochrome_only is True


def test_event_deduplication(tmp_path: Path) -> None:
    repo = PhotoOpsRepo(tmp_path / "test.db")
    ev1 = RawEvent(
        title="Kolkata Street Photography Salon",
        url="https://www.example.com/kolkata-salon/",
        source_name="salon_fip",
        event_type=EventType.SALON,
        patronage="FIP",
        patronage_id="FIP/2026/101",
        deadline="2026-12-30",
        categories=["Street", "Monochrome"],
    )
    ev2 = RawEvent(
        title="Kolkata Street Photography Salon",
        url="https://example.com/kolkata-salon",
        source_name="salon_fiap_psa",
        event_type=EventType.SALON,
        patronage="FIAP",
        patronage_id="FIP/2026/101",
        deadline="2026-12-30",
        categories=["Monochrome", "Open Color"],
        entry_fee_amount=15.0,
        entry_fee_currency="USD",
        is_free=False,
    )
    id1, created1 = repo.upsert_event(ev1)
    id2, created2 = repo.upsert_event(ev2)
    assert created1 is True
    assert created2 is False
    assert id1 == id2

    events = repo.list_events()
    assert len(events) == 1
    assert set(events[0].categories) == {"Street", "Monochrome", "Open Color"}
    assert events[0].entry_fee_amount == 15.0
    repo.close()


def test_archive_indexer_and_matcher(tmp_path: Path) -> None:
    archive_dir = tmp_path / "photos"
    archive_dir.mkdir()

    # Valid color landscape photo (1200x800)
    color_img = Image.new("RGB", (1200, 800), color=(200, 80, 40))
    color_img.save(archive_dir / "varanasi_street_morning.jpg")

    # Valid monochrome portrait photo (800x1200)
    bw_img = Image.new("L", (800, 1200), color=120)
    bw_img.save(archive_dir / "kolkata_monochrome_portrait.jpg")

    # Small UI asset that should be skipped (< 600px)
    logo_img = Image.new("RGBA", (120, 40), color=(255, 255, 255, 255))
    logo_img.save(archive_dir / "ivaf_logo.png")

    # Non-image file that should be ignored
    (archive_dir / "bundle.js.download").write_text("console.log(1);", encoding="utf-8")

    repo = PhotoOpsRepo(tmp_path / "test.db")
    res = index_archive_dirs(
        repo=repo,
        dirs=[str(archive_dir)],
        extensions=[".jpg", ".jpeg", ".png"],
        min_long_edge_px=600,
    )
    assert res["indexed"] == 2
    assert res["skipped"] == 1

    photos = repo.list_photos()
    assert len(photos) == 2
    by_name = {p.filename: p for p in photos}
    assert by_name["varanasi_street_morning.jpg"].is_monochrome is False
    assert by_name["kolkata_monochrome_portrait.jpg"].is_monochrome is True

    # Add an event with Street and Monochrome categories
    ev_id, _ = repo.upsert_event(
        RawEvent(
            title="Global Street & Monochrome Award",
            url="https://example.org/global-street",
            source_name="test",
            event_type=EventType.AWARD,
            deadline="2027-01-20",
            categories=["Street", "Monochrome"],
            image_specs=ImageSpecs(min_long_edge_px=1000),
        )
    )

    subs_dir = tmp_path / "submissions"
    mres = match_all_events(repo=repo, submissions_dir=subs_dir, max_per_category=3)
    assert mres["events_matched"] == 1
    assert (subs_dir / "global-street-award-2027-01-20" / "brief.md").exists() or any(
        subs_dir.glob("*/brief.md")
    )

    # Record submission for color photo, then re-run match to verify exclusion
    color_id = int(by_name["varanasi_street_morning.jpg"].id or 0)
    repo.record_submission(
        SubmissionRecord(
            event_id=ev_id,
            photo_id=color_id,
            category="Street",
            submitted_at="2026-12-15",
            outcome="pending",
        )
    )
    match_all_events(repo=repo, submissions_dir=subs_dir, max_per_category=3)
    brief = next(subs_dir.glob("*/brief.md")).read_text(encoding="utf-8")
    assert "varanasi_street_morning.jpg" not in brief
    assert "kolkata_monochrome_portrait.jpg" in brief
    repo.close()


class _DummyScraper(BaseScraper):
    name = "dummy"
    base_url = "https://example.com"

    def scrape(self, fetcher: PageFetcher) -> list[RawEvent]:
        html = """
        <div class="contest-item">
          <h3><a href="/award-1">International Travel Photo Award</a></h3>
          <p>Deadline: March 15, 2027. Free to enter. Min 2000 px.</p>
        </div>
        """
        return self.extract_cards_generic(html, self.base_url, [".contest-item"])


def test_generic_card_extraction(tmp_path: Path) -> None:
    fetcher = PageFetcher(cache_dir=tmp_path / "cache", use_playwright_fallback=False)
    events = _DummyScraper().scrape(fetcher)
    fetcher.close()
    assert len(events) == 1
    assert events[0].title == "International Travel Photo Award"
    assert events[0].deadline == "2027-03-15"
    assert events[0].is_free is True
    assert events[0].image_specs.min_long_edge_px == 2000


def test_web_ui_html_and_overview(tmp_path: Path) -> None:
    import json
    import threading
    import time
    import urllib.request

    from photo_ops.config import AppConfig
    from photo_ops.web.server import serve_ui

    cfg = AppConfig(root_dir=tmp_path)
    repo = PhotoOpsRepo(cfg.db_file)
    repo.upsert_event(
        RawEvent(
            title="Test UI Salon",
            url="https://example.org/ui-salon",
            source_name="test",
            event_type=EventType.SALON,
            country="India",
            acceptance_rate="~20%",
            prizes_awards="FIAP Medals",
        )
    )
    repo.close()

    t = threading.Thread(
        target=serve_ui,
        kwargs={"cfg": cfg, "port": 8777, "open_browser": False},
        daemon=True,
    )
    t.start()
    time.sleep(0.5)
    r_html = urllib.request.urlopen("http://127.0.0.1:8777/")
    assert r_html.status == 200
    assert b"Photo Ops Archive" in r_html.read()

    r_api = urllib.request.urlopen("http://127.0.0.1:8777/api/overview")
    assert r_api.status == 200
    payload = json.loads(r_api.read().decode("utf-8"))
    assert len(payload["events"]) == 1
    assert payload["events"][0]["country"] == "India"
    assert payload["events"][0]["acceptance_rate"] == "~20%"
    assert "discovered_sites" in payload
    assert "profiles" in payload


def test_archive_move_rename_disable_and_reentry(tmp_path: Path) -> None:
    from PIL import Image

    from photo_ops.archive.indexer import index_archive_dirs
    from photo_ops.archive.manager import create_folder, move_photos, rename_folder, rename_photo
    from photo_ops.archive.vision_tagger import tag_untagged_photos
    from photo_ops.db.models import SubmissionRecord
    from photo_ops.selector.matcher import select_for_event

    archive_root = tmp_path / "archive"
    create_folder(archive_root, "Sunita", tags=["street"])
    create_folder(archive_root, "BaWra11", tags=["wildlife"])
    img_path = archive_root / "Sunita" / "ghat.jpg"
    Image.new("RGB", (2400, 1600), color=(140, 120, 100)).save(img_path)

    repo = PhotoOpsRepo(tmp_path / "test.db")
    index_archive_dirs(repo, ["archive"], [".jpg"], 600, tmp_path)
    vres = tag_untagged_photos(repo, api_key=None)
    assert vres["tagged"] == 1

    photos = repo.list_photos()
    assert len(photos) == 1
    pid = int(photos[0].id)
    assert photos[0].profile == "Sunita"

    # Rename photo and move to BaWra11
    new_fn = rename_photo(repo, pid, "ghat_renamed.jpg")
    assert new_fn == "ghat_renamed.jpg"
    moved = move_photos(repo, archive_root, [pid], "BaWra11")
    assert moved == 1
    updated = repo.get_photo(pid)
    assert updated is not None and updated.profile == "BaWra11"

    # Rename folder
    new_rel = rename_folder(repo, archive_root, "BaWra11", "BaWra11_Pro")
    assert new_rel == "BaWra11_Pro"
    updated2 = repo.get_photo(pid)
    assert updated2 is not None and updated2.profile == "BaWra11_Pro"

    # Profile filter + disable toggle
    ev_id, _ = repo.upsert_event(
        RawEvent(
            title="FIAP Salon 1",
            url="https://example.org/fiap1",
            source_name="test",
            event_type=EventType.SALON,
            patronage="FIAP",
            categories=["Open"],
        )
    )
    ev1 = repo.list_events()[0]
    assert len(select_for_event(repo, ev1, repo.list_photos(), tmp_path / "subs", profiles=["Sunita"])) == 0
    assert len(select_for_event(repo, ev1, repo.list_photos(), tmp_path / "subs", profiles=["BaWra11_Pro"])) == 1

    repo.set_photo_enabled(pid, False)
    assert len(select_for_event(repo, ev1, repo.list_photos(), tmp_path / "subs")) == 0
    repo.set_photo_enabled(pid, True)

    # Salon circuit re-entry option (off by default, blocks when True)
    repo.record_submission(SubmissionRecord(event_id=ev_id, photo_id=pid, category="Open", submitted_at=""))
    ev2_id, _ = repo.upsert_event(
        RawEvent(
            title="FIAP Salon 2",
            url="https://example.org/fiap2",
            source_name="test",
            event_type=EventType.SALON,
            patronage="FIAP",
            categories=["Open"],
        )
    )
    ev2 = [e for e in repo.list_events() if e.id == ev2_id][0]
    assert len(select_for_event(repo, ev2, repo.list_photos(), tmp_path / "subs", avoid_circuit_reentry=False)) == 1
    assert len(select_for_event(repo, ev2, repo.list_photos(), tmp_path / "subs", avoid_circuit_reentry=True)) == 0
    repo.close()


def test_parse_fee_no_false_free(tmp_path: Path) -> None:
    from photo_ops.scrapers.date_fee_parser import parse_fee

    assert parse_fee("Royalty free photography contest on Freedom") == (None, "", None)
    assert parse_fee("Feel free to contact us. Free entry for students.") == (None, "", None)
    assert parse_fee("Cart $0 - Entry fee applies per image") == (None, "", None)
    assert parse_fee("Create a free account to submit. $20") == (20.0, "USD", False)
    assert parse_fee("Entry fee: 15 USD Category: SALON") == (15.0, "USD", False)
    assert parse_fee("Free to enter international photo award") == (0.0, "", True)
    assert parse_fee("No entry fee required") == (0.0, "", True)
    assert parse_fee("Entry fee: $25, grand prize $5000") == (25.0, "USD", False)

    repo = PhotoOpsRepo(tmp_path / "free_check.db")
    repo.upsert_event(
        RawEvent(
            title="False Free Contest",
            url="https://example.org/false-free",
            source_name="test",
            is_free=True,
            raw_snippet="Royalty free contest with entry fee per image",
        )
    )
    assert repo.sanitize_false_free_events() == 1
    ev = repo.list_events()[0]
    assert ev.is_free is None
    repo.close()


