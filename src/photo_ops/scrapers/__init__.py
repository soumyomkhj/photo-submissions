"""Web scrapers for photography competitions, salons, awards, and exhibitions."""

from photo_ops.scrapers.discovery import discover_new_sites
from photo_ops.scrapers.runner import run_all_scrapers

__all__ = ["discover_new_sites", "run_all_scrapers"]
