"""Eligibility filter and theme/quality photo selector for events."""

from __future__ import annotations

import json
import re
from pathlib import Path

from photo_ops.db.models import EventRecord, PhotoRecord, SelectionRecord
from photo_ops.db.repo import PhotoOpsRepo


def _tokenize(text: str) -> set[str]:
    return {w for w in re.split(r"[^a-z0-9]+", text.lower()) if len(w) >= 3}


def _is_mono_category(category: str) -> bool:
    low = category.lower()
    return any(k in low for k in ("monochrome", "black and white", "b&w", "bw"))


def _score_photo_for_category(
    photo: PhotoRecord, event: EventRecord, category: str
) -> tuple[float, str]:
    target_tokens = _tokenize(f"{event.title} {category} {event.rules_summary}")
    photo_tokens = _tokenize(
        f"{photo.genre} {' '.join(photo.tags)} {photo.caption} {photo.filename}"
    )
    overlap = sorted(target_tokens & photo_tokens)
    tag_bonus = min(len(overlap) * 1.25, 5.0)
    res_bonus = 1.0 if max(photo.width, photo.height) >= 2400 else 0.5
    score = round(float(photo.quality_score) + tag_bonus + res_bonus, 2)

    reasons = [f"quality={photo.quality_score:.1f}", f"{photo.width}x{photo.height}"]
    if photo.genre:
        reasons.append(f"genre={photo.genre}")
    if overlap:
        reasons.append("matched=" + ",".join(overlap[:5]))
    return score, "; ".join(reasons)


def select_for_event(
    repo: PhotoOpsRepo,
    event: EventRecord,
    photos: list[PhotoRecord],
    submissions_dir: Path,
    max_per_category: int = 5,
    profiles: list[str] | None = None,
    avoid_circuit_reentry: bool = False,
) -> list[SelectionRecord]:
    if not photos:
        return []

    submitted_ids = repo.get_submitted_photo_ids(event.id)
    if avoid_circuit_reentry and event.patronage:
        submitted_ids |= repo.get_submitted_photo_ids_for_patronage(event.patronage)
    profile_filter = {p.strip() for p in (profiles or []) if p.strip()}
    categories = event.categories or ["Open"]
    # Process specific themed categories before generic Open categories so specialized photos aren't consumed by Open
    ordered_cats = sorted(
        categories,
        key=lambda c: (1 if c.lower().startswith("open") else 0, c.lower()),
    )
    min_px = event.image_specs.min_long_edge_px or 0
    event_mono_only = event.image_specs.monochrome_only
    used_in_event: set[int] = set()

    all_selections: list[SelectionRecord] = []
    bundle_data: dict[str, object] = {
        "event": {
            "id": event.id,
            "slug": event.slug,
            "title": event.title,
            "type": event.event_type.value,
            "deadline": event.deadline,
            "url": event.url,
            "patronage": event.patronage,
        },
        "categories": {},
    }

    brief_lines = [
        f"# Submission Brief: {event.title}",
        "",
        f"- **Type:** {event.event_type.value}",
        f"- **Deadline:** {event.deadline or 'TBD'}",
        f"- **URL:** {event.url}",
        f"- **Patronage:** {event.patronage or '-'}",
        f"- **Min Long Edge:** {min_px or 'Not specified'}",
        "",
    ]

    for cat in ordered_cats:
        mono_req = event_mono_only or _is_mono_category(cat)
        candidates: list[tuple[float, str, PhotoRecord]] = []
        for p in photos:
            if p.id is None or not p.enabled or p.id in submitted_ids or p.id in used_in_event:
                continue
            if profile_filter and p.profile not in profile_filter:
                continue
            if min_px and max(p.width, p.height) < min_px:
                continue
            if mono_req and not p.is_monochrome:
                continue
            score, rationale = _score_photo_for_category(p, event, cat)
            candidates.append((score, rationale, p))

        candidates.sort(key=lambda item: item[0], reverse=True)
        # Ensure each active profile gets fair representation without repeating a photo across sections
        active_profiles = {item[2].profile or "" for item in candidates}
        per_prof_cap = max(2, max_per_category // max(1, len(active_profiles))) if len(active_profiles) > 1 else max_per_category
        by_prof: dict[str, list[tuple[float, str, PhotoRecord]]] = {}
        for item in candidates:
            prof = item[2].profile or ""
            bucket = by_prof.setdefault(prof, [])
            if len(bucket) < per_prof_cap:
                bucket.append(item)
        top = [item for bucket in by_prof.values() for item in bucket]
        top.sort(key=lambda item: item[0], reverse=True)
        for _, _, chosen in top:
            if chosen.id is not None:
                used_in_event.add(int(chosen.id))

        brief_lines.append(f"## Category: {cat}")
        brief_lines.append("")
        cat_list = []
        for rank_idx, (score, rationale, p) in enumerate(top, start=1):
            sel = SelectionRecord(
                event_id=event.id,
                photo_id=int(p.id),
                category=cat,
                match_score=score,
                rationale=rationale,
                rank=rank_idx,
                status="proposed",
            )
            all_selections.append(sel)
            cat_list.append(
                {
                    "rank": rank_idx,
                    "photo_id": p.id,
                    "filename": p.filename,
                    "file_path": p.file_path,
                    "score": score,
                    "rationale": rationale,
                }
            )
            brief_lines.append(
                f"{rank_idx}. **{p.filename}** (score {score}) - {rationale}  \n   `{p.file_path}`"
            )
        if not top:
            brief_lines.append("_No eligible photos matched hard filters._")
        brief_lines.append("")
        bundle_data["categories"][cat] = cat_list  # type: ignore[index]

    repo.replace_selections(event.id, all_selections)

    ev_dir = submissions_dir / event.slug
    ev_dir.mkdir(parents=True, exist_ok=True)
    (ev_dir / "brief.md").write_text("\n".join(brief_lines), encoding="utf-8")
    (ev_dir / "selection.json").write_text(json.dumps(bundle_data, indent=2), encoding="utf-8")
    return all_selections


def match_all_events(
    repo: PhotoOpsRepo,
    submissions_dir: Path,
    max_per_category: int = 5,
    limit_events: int = 200,
    profiles: list[str] | None = None,
    avoid_circuit_reentry: bool = False,
) -> dict[str, int]:
    events = repo.list_events(limit=limit_events)
    photos = repo.list_photos()
    events_matched = 0
    total_selections = 0
    for ev in events:
        sels = select_for_event(
            repo=repo,
            event=ev,
            photos=photos,
            submissions_dir=submissions_dir,
            max_per_category=max_per_category,
            profiles=profiles,
            avoid_circuit_reentry=avoid_circuit_reentry,
        )
        if sels:
            events_matched += 1
            total_selections += len(sels)
    return {"events_matched": events_matched, "total_selections": total_selections}
