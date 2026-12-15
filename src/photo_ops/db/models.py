"""Domain models for events, photos, selections, and submissions."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class EventType(str, Enum):
    COMPETITION = "competition"
    SALON = "salon"
    CONTEST = "contest"
    AWARD = "award"
    EXHIBITION = "exhibition"
    GRANT = "grant"


class ImageSpecs(BaseModel):
    min_long_edge_px: int | None = None
    max_long_edge_px: int | None = None
    max_file_size_mb: float | None = None
    color_space: str | None = None
    allow_ai: bool | None = None
    allow_composite: bool | None = None
    monochrome_only: bool = False


class RawEvent(BaseModel):
    title: str
    url: str
    source_name: str
    organizer: str = ""
    event_type: EventType = EventType.COMPETITION
    patronage: str = ""
    patronage_id: str = ""
    deadline: str | None = None  # YYYY-MM-DD when known
    entry_fee_amount: float | None = None
    entry_fee_currency: str = ""
    is_free: bool | None = None
    categories: list[str] = Field(default_factory=list)
    image_specs: ImageSpecs = Field(default_factory=ImageSpecs)
    rules_summary: str = ""
    country: str = ""
    acceptance_rate: str = ""
    prizes_awards: str = ""
    raw_snippet: str = ""


class EventRecord(RawEvent):
    id: int
    slug: str
    status: str = "discovered"
    discovered_at: str
    updated_at: str


class PhotoRecord(BaseModel):
    id: int | None = None
    file_path: str
    filename: str
    profile: str = ""
    rel_folder: str = ""
    phash: str
    sha256: str
    width: int
    height: int
    aspect_ratio: float
    orientation: str  # landscape | portrait | square
    is_monochrome: bool = False
    exif: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    genre: str = ""
    caption: str = ""
    quality_score: float = 0.0
    enabled: bool = True
    indexed_at: str = ""


class SelectionRecord(BaseModel):
    id: int | None = None
    event_id: int
    photo_id: int
    category: str
    match_score: float
    rationale: str = ""
    rank: int = 1
    status: str = "proposed"
    created_at: str = ""


class SubmissionRecord(BaseModel):
    id: int | None = None
    event_id: int
    photo_id: int
    category: str
    submitted_at: str
    fee_paid: float = 0.0
    confirmation_ref: str = ""
    outcome: str = "pending"
    notes: str = ""
