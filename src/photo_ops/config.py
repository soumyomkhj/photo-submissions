"""Configuration loader for photo_ops."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field


class ArchiveConfig(BaseModel):
    dirs: list[str] = Field(default_factory=lambda: ["dummy_archive"])
    extensions: list[str] = Field(
        default_factory=lambda: [".jpg", ".jpeg", ".png", ".tif", ".tiff"]
    )
    min_long_edge_px: int = 600


class ScrapingConfig(BaseModel):
    timeout_seconds: int = 25
    max_retries: int = 2
    use_playwright_fallback: bool = True
    sources: dict[str, bool] = Field(default_factory=dict)


class SelectionConfig(BaseModel):
    max_candidates_per_category: int = 5
    prefer_vision_llm: bool = True
    gemini_model: str = "gemini-2.5-flash"
    freellmapi_model: str = "auto"
    avoid_circuit_reentry: bool = False


class AppConfig(BaseModel):
    root_dir: Path = Field(default_factory=Path.cwd)
    database_path: str = "data/photo_ops.db"
    cache_dir: str = "data/cache"
    catalog_dir: str = "catalog"
    submissions_dir: str = "submissions"
    archive: ArchiveConfig = Field(default_factory=ArchiveConfig)
    scraping: ScrapingConfig = Field(default_factory=ScrapingConfig)
    selection: SelectionConfig = Field(default_factory=SelectionConfig)

    @property
    def db_file(self) -> Path:
        return self.root_dir / self.database_path

    @property
    def cache_path(self) -> Path:
        return self.root_dir / self.cache_dir

    @property
    def catalog_path(self) -> Path:
        return self.root_dir / self.catalog_dir

    @property
    def submissions_path(self) -> Path:
        return self.root_dir / self.submissions_dir

    @property
    def gemini_api_key(self) -> str | None:
        return os.getenv("GEMINI_API_KEY") or None

    @property
    def freellmapi_base_url(self) -> str | None:
        return os.getenv("FREELLMAPI_BASE_URL") or None

    @property
    def freellmapi_api_key(self) -> str | None:
        return os.getenv("FREELLMAPI_API_KEY") or None


def load_config(config_path: Path | None = None, root_dir: Path | None = None) -> AppConfig:
    """Load config.yaml and .env from root_dir (defaults to CWD)."""
    base = (root_dir or Path.cwd()).resolve()
    load_dotenv(base / ".env")
    cfg_file = config_path or (base / "config.yaml")
    raw: dict[str, Any] = {}
    if cfg_file.exists():
        raw = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {}
    raw["root_dir"] = base
    return AppConfig(**raw)
