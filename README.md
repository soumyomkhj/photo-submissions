# photo-submissions (`photo-ops`)

Central repository for discovering photography competitions, salons, contests, awards, and exhibitions, indexing your photo archive, and selecting candidate photos per event.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
playwright install chromium
```

Copy `.env.example` to `.env` and optionally set `GEMINI_API_KEY` for Vision LLM photo tagging and semantic ranking.

## CLI Usage

```powershell
photo-ops init
photo-ops index
photo-ops scrape --all
photo-ops match
photo-ops status
```

## Outputs

- `data/photo_ops.db` — SQLite store for events, photos, selections, and submissions
- `catalog/` — Markdown views (`events.md`, `salons.md`, `archive.md`, `submissions.md`)
- `submissions/<event-slug>/` — Per-event candidate photo briefs and selection JSON
