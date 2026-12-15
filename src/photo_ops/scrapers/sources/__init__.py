"""Source-specific scrapers registry."""

from photo_ops.scrapers.sources.all_about_photo import AllAboutPhotoScraper
from photo_ops.scrapers.sources.call_for_entries import CallForEntriesScraper
from photo_ops.scrapers.sources.direct_awards import DirectAwardsScraper
from photo_ops.scrapers.sources.directory_feeds import (
    ArtDeadlineScraper,
    ForPhotographersOnlyScraper,
    FotoclubMdScraper,
    OpenCallsAiScraper,
    OrganizerWatchScraper,
    ShutterCallsScraper,
    WinPhotoScraper,
)
from photo_ops.scrapers.sources.gpu_salons import GpuSalonsScraper
from photo_ops.scrapers.sources.lenscratch import LenscratchScraper
from photo_ops.scrapers.sources.phmuseum import PhMuseumScraper
from photo_ops.scrapers.sources.photo2359 import Photo2359Scraper
from photo_ops.scrapers.sources.photocontest_deadlines import PhotoContestDeadlinesScraper
from photo_ops.scrapers.sources.photocontest_guru import PhotoContestGuruScraper
from photo_ops.scrapers.sources.photocontest_live import PhotoContestLiveScraper
from photo_ops.scrapers.sources.picter import PicterScraper
from photo_ops.scrapers.sources.psa_exhibitions import PsaExhibitionsScraper
from photo_ops.scrapers.sources.salon_fiap_psa import SalonFiapPsaScraper
from photo_ops.scrapers.sources.salon_fip import SalonFipScraper

SCRAPER_REGISTRY = {
    "gpu_salons": GpuSalonsScraper,
    "psa_exhibitions": PsaExhibitionsScraper,
    "lenscratch": LenscratchScraper,
    "call_for_entries": CallForEntriesScraper,
    "photo2359": Photo2359Scraper,
    "artdeadline": ArtDeadlineScraper,
    "fotoclub_md": FotoclubMdScraper,
    "winphoto": WinPhotoScraper,
    "opencalls_ai": OpenCallsAiScraper,
    "shuttercalls": ShutterCallsScraper,
    "for_photographers_only": ForPhotographersOnlyScraper,
    "organizer_watches": OrganizerWatchScraper,
    "photocontest_deadlines": PhotoContestDeadlinesScraper,
    "photocontest_guru": PhotoContestGuruScraper,
    "photocontest_live": PhotoContestLiveScraper,
    "all_about_photo": AllAboutPhotoScraper,
    "phmuseum": PhMuseumScraper,
    "picter": PicterScraper,
    "salon_fip": SalonFipScraper,
    "salon_fiap_psa": SalonFiapPsaScraper,
    "direct_awards": DirectAwardsScraper,
}

__all__ = ["SCRAPER_REGISTRY"]
