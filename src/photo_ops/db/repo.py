"""Repository data-access and deduplication layer."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse, urlunparse

from photo_ops.db.models import (
    EventRecord,
    EventType,
    ImageSpecs,
    PhotoRecord,
    RawEvent,
    SelectionRecord,
    SubmissionRecord,
)
from photo_ops.db.schema import get_connection


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower().removeprefix("www.")
    path = parsed.path.rstrip("/") or "/"
    return urlunparse((scheme, netloc, path, "", parsed.query, ""))


def normalize_title(title: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    return re.sub(r"\s+", " ", cleaned)


def slugify(text: str, max_len: int = 64) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug[:max_len].strip("-")) or "event"


class PhotoOpsRepo:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.conn: sqlite3.Connection = get_connection(db_path)

    def close(self) -> None:
        self.conn.close()

    def _find_duplicate_event(self, raw: RawEvent, norm_url: str, norm_title: str) -> sqlite3.Row | None:
        cur = self.conn.execute(
            "SELECT * FROM events WHERE normalized_url = ?", (norm_url,)
        )
        row = cur.fetchone()
        if row:
            return row

        if raw.patronage_id:
            cur = self.conn.execute(
                "SELECT * FROM events WHERE patronage_id = ? AND patronage_id != ''",
                (raw.patronage_id,),
            )
            row = cur.fetchone()
            if row:
                return row

        if raw.deadline:
            cur = self.conn.execute(
                "SELECT * FROM events WHERE normalized_title = ? AND deadline = ?",
                (norm_title, raw.deadline),
            )
        else:
            cur = self.conn.execute(
                "SELECT * FROM events WHERE normalized_title = ?",
                (norm_title,),
            )
        return cur.fetchone()

    def _unique_slug(self, base_slug: str) -> str:
        candidate = base_slug
        idx = 2
        while self.conn.execute("SELECT 1 FROM events WHERE slug = ?", (candidate,)).fetchone():
            candidate = f"{base_slug}-{idx}"
            idx += 1
        return candidate

    def upsert_event(self, raw: RawEvent) -> tuple[int, bool]:
        """Insert or merge an event. Returns (event_id, created)."""
        now = _utc_now()
        norm_url = normalize_url(raw.url)
        norm_title = normalize_title(raw.title)
        existing = self._find_duplicate_event(raw, norm_url, norm_title)

        if existing is None:
            slug_seed = f"{raw.title} {raw.deadline or ''}".strip()
            slug = self._unique_slug(slugify(slug_seed))
            cur = self.conn.execute(
                """
                INSERT INTO events (
                    slug, title, normalized_title, organizer, event_type,
                    patronage, patronage_id, url, normalized_url, source_name,
                    deadline, entry_fee_amount, entry_fee_currency, is_free,
                    categories_json, image_specs_json, rules_summary, country,
                    acceptance_rate, prizes_awards, raw_snippet, status, discovered_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'discovered', ?, ?)
                """,
                (
                    slug,
                    raw.title.strip(),
                    norm_title,
                    raw.organizer.strip(),
                    raw.event_type.value,
                    raw.patronage.strip(),
                    raw.patronage_id.strip(),
                    raw.url.strip(),
                    norm_url,
                    raw.source_name,
                    raw.deadline,
                    raw.entry_fee_amount,
                    raw.entry_fee_currency,
                    None if raw.is_free is None else int(raw.is_free),
                    json.dumps(raw.categories),
                    raw.image_specs.model_dump_json(),
                    raw.rules_summary.strip(),
                    raw.country.strip(),
                    raw.acceptance_rate.strip(),
                    raw.prizes_awards.strip(),
                    raw.raw_snippet[:2000],
                    now,
                    now,
                ),
            )
            self.conn.commit()
            return int(cur.lastrowid), True

        # Merge richer fields into existing record
        old_cats = json.loads(existing["categories_json"] or "[]")
        merged_cats = list(dict.fromkeys(old_cats + raw.categories))
        old_specs = json.loads(existing["image_specs_json"] or "{}")
        new_specs = raw.image_specs.model_dump(exclude_none=True)
        merged_specs = {**old_specs, **new_specs}

        self.conn.execute(
            """
            UPDATE events SET
                organizer = COALESCE(NULLIF(organizer, ''), ?),
                patronage = COALESCE(NULLIF(patronage, ''), ?),
                patronage_id = COALESCE(NULLIF(patronage_id, ''), ?),
                deadline = COALESCE(?, deadline),
                entry_fee_amount = ?,
                entry_fee_currency = ?,
                is_free = ?,
                categories_json = ?,
                image_specs_json = ?,
                rules_summary = COALESCE(NULLIF(rules_summary, ''), ?),
                country = COALESCE(NULLIF(?, ''), country),
                acceptance_rate = COALESCE(NULLIF(?, ''), acceptance_rate),
                prizes_awards = COALESCE(NULLIF(?, ''), prizes_awards),
                updated_at = ?
            WHERE id = ?
            """,
            (
                raw.organizer.strip(),
                raw.patronage.strip(),
                raw.patronage_id.strip(),
                raw.deadline,
                raw.entry_fee_amount,
                raw.entry_fee_currency,
                None if raw.is_free is None else int(raw.is_free),
                json.dumps(merged_cats),
                json.dumps(merged_specs),
                raw.rules_summary.strip(),
                raw.country.strip(),
                raw.acceptance_rate.strip(),
                raw.prizes_awards.strip(),
                now,
                existing["id"],
            ),
        )
        self.conn.commit()
        return int(existing["id"]), False

    def _row_to_event(self, row: sqlite3.Row) -> EventRecord:
        return EventRecord(
            id=row["id"],
            slug=row["slug"],
            title=row["title"],
            organizer=row["organizer"],
            event_type=EventType(row["event_type"]),
            patronage=row["patronage"],
            patronage_id=row["patronage_id"],
            url=row["url"],
            source_name=row["source_name"],
            deadline=row["deadline"],
            entry_fee_amount=row["entry_fee_amount"],
            entry_fee_currency=row["entry_fee_currency"],
            is_free=None if row["is_free"] is None else bool(row["is_free"]),
            categories=json.loads(row["categories_json"] or "[]"),
            image_specs=ImageSpecs(**json.loads(row["image_specs_json"] or "{}")),
            rules_summary=row["rules_summary"],
            country=row["country"],
            acceptance_rate=row["acceptance_rate"],
            prizes_awards=row["prizes_awards"],
            raw_snippet=row["raw_snippet"],
            status=row["status"],
            discovered_at=row["discovered_at"],
            updated_at=row["updated_at"],
        )

    def list_events(self, event_type: str | None = None, limit: int = 500) -> list[EventRecord]:
        sql = "SELECT * FROM events"
        params: list[object] = []
        if event_type:
            sql += " WHERE event_type = ?"
            params.append(event_type)
        sql += " ORDER BY CASE WHEN deadline IS NULL THEN 1 ELSE 0 END, deadline ASC, title ASC LIMIT ?"
        params.append(limit)
        rows = self.conn.execute(sql, params).fetchall()
        return [self._row_to_event(r) for r in rows]

    def get_event_by_slug(self, slug: str) -> EventRecord | None:
        row = self.conn.execute("SELECT * FROM events WHERE slug = ?", (slug,)).fetchone()
        return self._row_to_event(row) if row else None

    def get_event(self, event_id: int) -> EventRecord | None:
        row = self.conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        return self._row_to_event(row) if row else None

    def update_event_fields(self, event_id: int, fields: dict[str, object]) -> None:
        now = _utc_now()
        cats = fields.get("categories")
        cats_json = json.dumps(cats) if isinstance(cats, list) else None
        is_free_val = fields.get("is_free")
        is_free_db = None if is_free_val is None else (1 if is_free_val else 0)
        fee_raw = fields.get("entry_fee_amount")
        fee_amt = float(fee_raw) if fee_raw not in (None, "") else None
        self.conn.execute(
            """
            UPDATE events SET
                title = COALESCE(?, title),
                url = COALESCE(?, url),
                deadline = ?,
                country = COALESCE(?, country),
                entry_fee_amount = ?,
                entry_fee_currency = COALESCE(?, entry_fee_currency),
                is_free = ?,
                prizes_awards = COALESCE(?, prizes_awards),
                acceptance_rate = COALESCE(?, acceptance_rate),
                categories_json = COALESCE(?, categories_json),
                updated_at = ?
            WHERE id = ?
            """,
            (
                fields.get("title"),
                fields.get("url"),
                fields.get("deadline") or None,
                fields.get("country"),
                fee_amt,
                fields.get("entry_fee_currency"),
                is_free_db,
                fields.get("prizes_awards"),
                fields.get("acceptance_rate"),
                cats_json,
                now,
                event_id,
            ),
        )
        self.conn.commit()

    def upsert_photo(self, photo: PhotoRecord) -> int:
        now = _utc_now()
        existing = self.conn.execute(
            "SELECT id, tags_json, genre, caption, quality_score FROM photos WHERE file_path = ?",
            (photo.file_path,),
        ).fetchone()
        if existing is None:
            cur = self.conn.execute(
                """
                INSERT INTO photos (
                    file_path, filename, profile, rel_folder, phash, sha256, width, height,
                    aspect_ratio, orientation, is_monochrome, exif_json,
                    tags_json, genre, caption, quality_score, indexed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    photo.file_path,
                    photo.filename,
                    photo.profile,
                    photo.rel_folder,
                    photo.phash,
                    photo.sha256,
                    photo.width,
                    photo.height,
                    photo.aspect_ratio,
                    photo.orientation,
                    int(photo.is_monochrome),
                    json.dumps(photo.exif),
                    json.dumps(photo.tags),
                    photo.genre,
                    photo.caption,
                    photo.quality_score,
                    now,
                ),
            )
            self.conn.commit()
            return int(cur.lastrowid)

        # Preserve existing AI tags if new record has none
        tags = photo.tags or json.loads(existing["tags_json"] or "[]")
        genre = photo.genre or existing["genre"]
        caption = photo.caption or existing["caption"]
        quality = photo.quality_score or existing["quality_score"]
        self.conn.execute(
            """
            UPDATE photos SET
                profile = ?, rel_folder = ?, phash = ?, sha256 = ?, width = ?, height = ?, aspect_ratio = ?,
                orientation = ?, is_monochrome = ?, exif_json = ?,
                tags_json = ?, genre = ?, caption = ?, quality_score = ?, indexed_at = ?
            WHERE id = ?
            """,
            (
                photo.profile,
                photo.rel_folder,
                photo.phash,
                photo.sha256,
                photo.width,
                photo.height,
                photo.aspect_ratio,
                photo.orientation,
                int(photo.is_monochrome),
                json.dumps(photo.exif),
                json.dumps(tags),
                genre,
                caption,
                quality,
                now,
                existing["id"],
            ),
        )
        self.conn.commit()
        return int(existing["id"])

    def update_photo_vision(
        self, photo_id: int, genre: str, tags: list[str], caption: str, quality_score: float
    ) -> None:
        self.conn.execute(
            "UPDATE photos SET genre = ?, tags_json = ?, caption = ?, quality_score = ? WHERE id = ?",
            (genre, json.dumps(tags), caption, quality_score, photo_id),
        )
        self.conn.commit()

    def list_photos(self) -> list[PhotoRecord]:
        rows = self.conn.execute("SELECT * FROM photos ORDER BY id ASC").fetchall()
        return [
            PhotoRecord(
                id=r["id"],
                file_path=r["file_path"],
                filename=r["filename"],
                profile=r["profile"] if "profile" in r.keys() else "",
                rel_folder=r["rel_folder"] if "rel_folder" in r.keys() else "",
                phash=r["phash"],
                sha256=r["sha256"],
                width=r["width"],
                height=r["height"],
                aspect_ratio=r["aspect_ratio"],
                orientation=r["orientation"],
                is_monochrome=bool(r["is_monochrome"]),
                exif=json.loads(r["exif_json"] or "{}"),
                tags=json.loads(r["tags_json"] or "[]"),
                genre=r["genre"],
                caption=r["caption"],
                quality_score=r["quality_score"],
                enabled=bool(r["enabled"]) if "enabled" in r.keys() else True,
                indexed_at=r["indexed_at"],
            )
            for r in rows
        ]

    def get_photo(self, photo_id: int) -> PhotoRecord | None:
        r = self.conn.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()
        if not r:
            return None
        return PhotoRecord(
            id=r["id"],
            file_path=r["file_path"],
            filename=r["filename"],
            profile=r["profile"] if "profile" in r.keys() else "",
            rel_folder=r["rel_folder"] if "rel_folder" in r.keys() else "",
            phash=r["phash"],
            sha256=r["sha256"],
            width=r["width"],
            height=r["height"],
            aspect_ratio=r["aspect_ratio"],
            orientation=r["orientation"],
            is_monochrome=bool(r["is_monochrome"]),
            exif=json.loads(r["exif_json"] or "{}"),
            tags=json.loads(r["tags_json"] or "[]"),
            genre=r["genre"],
            caption=r["caption"],
            quality_score=r["quality_score"],
            enabled=bool(r["enabled"]) if "enabled" in r.keys() else True,
            indexed_at=r["indexed_at"],
        )

    def set_photo_enabled(self, photo_id: int, enabled: bool) -> None:
        self.conn.execute(
            "UPDATE photos SET enabled = ? WHERE id = ?",
            (1 if enabled else 0, photo_id),
        )
        self.conn.commit()

    def update_photo_location(
        self,
        photo_id: int,
        file_path: str,
        filename: str,
        profile: str,
        rel_folder: str,
    ) -> None:
        self.conn.execute(
            "UPDATE photos SET file_path = ?, filename = ?, profile = ?, rel_folder = ? WHERE id = ?",
            (file_path, filename, profile, rel_folder, photo_id),
        )
        self.conn.commit()

    def replace_selections(self, event_id: int, selections: list[SelectionRecord]) -> None:
        now = _utc_now()
        self.conn.execute("DELETE FROM selections WHERE event_id = ?", (event_id,))
        for sel in selections:
            self.conn.execute(
                """
                INSERT INTO selections (
                    event_id, photo_id, category, match_score, rationale, rank, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    sel.photo_id,
                    sel.category,
                    sel.match_score,
                    sel.rationale,
                    sel.rank,
                    sel.status,
                    now,
                ),
            )
        self.conn.commit()

    def get_submitted_photo_ids(self, event_id: int) -> set[int]:
        rows = self.conn.execute(
            "SELECT DISTINCT photo_id FROM submissions WHERE event_id = ?", (event_id,)
        ).fetchall()
        return {int(r["photo_id"]) for r in rows}

    def get_submitted_photo_ids_for_patronage(self, patronage: str) -> set[int]:
        if not patronage.strip():
            return set()
        rows = self.conn.execute(
            """
            SELECT DISTINCT s.photo_id
            FROM submissions s
            JOIN events e ON e.id = s.event_id
            WHERE e.patronage != '' AND LOWER(e.patronage) = LOWER(?)
            """,
            (patronage.strip(),),
        ).fetchall()
        return {int(r["photo_id"]) for r in rows}

    def get_awarded_photo_ids(self) -> set[int]:
        rows = self.conn.execute(
            "SELECT DISTINCT photo_id FROM submissions WHERE outcome = 'awarded'"
        ).fetchall()
        return {int(r["photo_id"]) for r in rows}

    def record_submission(self, sub: SubmissionRecord) -> int:
        cur = self.conn.execute(
            """
            INSERT INTO submissions (
                event_id, photo_id, category, submitted_at, fee_paid, confirmation_ref, outcome, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sub.event_id,
                sub.photo_id,
                sub.category,
                sub.submitted_at or _utc_now(),
                sub.fee_paid,
                sub.confirmation_ref,
                sub.outcome,
                sub.notes,
            ),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def list_submissions(self) -> list[dict[str, object]]:
        rows = self.conn.execute(
            """
            SELECT s.*, e.title AS event_title, e.slug AS event_slug, p.filename AS photo_filename
            FROM submissions s
            JOIN events e ON e.id = s.event_id
            JOIN photos p ON p.id = s.photo_id
            ORDER BY s.submitted_at DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]

    def log_scrape_run(
        self,
        source_name: str,
        started_at: str,
        found_count: int,
        created_count: int,
        updated_count: int,
        error: str = "",
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO scrape_runs (
                source_name, started_at, finished_at, found_count, created_count, updated_count, error
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (source_name, started_at, _utc_now(), found_count, created_count, updated_count, error),
        )
        self.conn.commit()

    def upsert_discovered_site(
        self, url: str, domain: str, title: str, status: str = "candidate", events_found: int = 0
    ) -> None:
        now = _utc_now()
        self.conn.execute(
            """
            INSERT INTO discovered_sites (url, domain, title, status, events_found, discovered_at, last_checked_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET
                title = COALESCE(NULLIF(excluded.title, ''), discovered_sites.title),
                status = excluded.status,
                events_found = excluded.events_found,
                last_checked_at = excluded.last_checked_at
            """,
            (url, domain, title, status, events_found, now, now),
        )
        self.conn.commit()

    def list_discovered_sites(self, limit: int = 200) -> list[dict[str, object]]:
        rows = self.conn.execute(
            "SELECT * FROM discovered_sites ORDER BY CASE WHEN status = 'built-in' THEN 0 ELSE 1 END, events_found DESC, discovered_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def seed_builtin_sites(self, sites: list[tuple[str, str, str, str]]) -> None:
        """Ensure built-in scraper sites are present in discovered_sites with live event counts."""
        now = _utc_now()
        counts = dict(
            self.conn.execute("SELECT source_name, COUNT(*) FROM events GROUP BY source_name").fetchall()
        )
        for url, domain, title, source_name in sites:
            ev_count = int(counts.get(source_name, 0))
            self.conn.execute(
                """
                INSERT INTO discovered_sites (url, domain, title, status, events_found, discovered_at, last_checked_at)
                VALUES (?, ?, ?, 'built-in', ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    events_found = excluded.events_found,
                    last_checked_at = excluded.last_checked_at
                """,
                (url, domain, title, ev_count, now, now),
            )
        self.conn.commit()

    def delete_discovered_site(self, site_id: int) -> None:
        self.conn.execute("DELETE FROM discovered_sites WHERE id = ?", (site_id,))
        self.conn.commit()

    def sanitize_false_free_events(self) -> int:
        """Re-verify rows marked is_free=1 against strict parse_fee(raw_snippet) and clear false positives."""
        from photo_ops.scrapers.date_fee_parser import parse_fee

        rows = self.conn.execute(
            "SELECT id, raw_snippet, entry_fee_amount, entry_fee_currency FROM events WHERE is_free = 1"
        ).fetchall()
        cleared = 0
        for r in rows:
            snippet = str(r["raw_snippet"] or "")
            amt, cur, is_free = parse_fee(snippet)
            if is_free is not True:
                self.conn.execute(
                    "UPDATE events SET entry_fee_amount = ?, entry_fee_currency = ?, is_free = ? WHERE id = ?",
                    (amt, cur, None if is_free is None else int(is_free), r["id"]),
                )
                cleared += 1
        if cleared:
            self.conn.commit()
        return cleared

    def stats(self) -> dict[str, object]:
        events_total = self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        by_type = dict(
            self.conn.execute(
                "SELECT event_type, COUNT(*) FROM events GROUP BY event_type"
            ).fetchall()
        )
        by_source = dict(
            self.conn.execute(
                "SELECT source_name, COUNT(*) FROM events GROUP BY source_name"
            ).fetchall()
        )
        photos_total = self.conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
        selections_total = self.conn.execute("SELECT COUNT(*) FROM selections").fetchone()[0]
        submissions_total = self.conn.execute("SELECT COUNT(*) FROM submissions").fetchone()[0]
        return {
            "events_total": events_total,
            "events_by_type": by_type,
            "events_by_source": by_source,
            "photos_total": photos_total,
            "selections_total": selections_total,
            "submissions_total": submissions_total,
        }
