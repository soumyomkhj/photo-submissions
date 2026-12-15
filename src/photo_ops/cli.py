"""Typer CLI for photo-ops."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from photo_ops.archive import index_archive_dirs, tag_untagged_photos
from photo_ops.config import load_config
from photo_ops.db import PhotoOpsRepo, SubmissionRecord
from photo_ops.db.exporter import export_catalog, export_pages
from photo_ops.scrapers import discover_new_sites, run_all_scrapers
from photo_ops.selector import match_all_events
from photo_ops.web import serve_ui

app = typer.Typer(help="Photography competitions, salons, archive, and auto-selection CLI.")
console = Console()


@app.command()
def init(root: Optional[Path] = typer.Option(None, help="Repository root path")) -> None:
    """Initialize SQLite database and catalog directory."""
    cfg = load_config(root_dir=root)
    repo = PhotoOpsRepo(cfg.db_file)
    export_catalog(repo, cfg.catalog_path)
    repo.close()
    console.print(f"[green]Initialized[/green] database at {cfg.db_file}")


@app.command()
def index(
    tag_vision: bool = typer.Option(True, help="Run Vision LLM tagging if GEMINI_API_KEY is set"),
    root: Optional[Path] = typer.Option(None, help="Repository root path"),
) -> None:
    """Index local photo archive directories and optionally tag with Vision LLM."""
    cfg = load_config(root_dir=root)
    repo = PhotoOpsRepo(cfg.db_file)
    res = index_archive_dirs(
        repo=repo,
        dirs=cfg.archive.dirs,
        extensions=cfg.archive.extensions,
        min_long_edge_px=cfg.archive.min_long_edge_px,
        root_dir=cfg.root_dir,
    )
    console.print(
        f"Indexed: {res['indexed']} photos (scanned={res['scanned']}, skipped={res['skipped']})"
    )
    if tag_vision:
        vres = tag_untagged_photos(
            repo=repo,
            api_key=cfg.gemini_api_key if cfg.selection.prefer_vision_llm else None,
            model=cfg.selection.gemini_model,
            freellmapi_base_url=cfg.freellmapi_base_url,
            freellmapi_api_key=cfg.freellmapi_api_key,
            freellmapi_model=cfg.selection.freellmapi_model,
        )
        console.print(f"Vision tagged ({vres.get('mode', 'local')}): {vres['tagged']} (errors={vres['errors']})")
    export_catalog(repo, cfg.catalog_path)
    repo.close()


@app.command()
def scrape(
    all_sources: bool = typer.Option(True, "--all/--no-all", help="Run all enabled scrapers"),
    source: Optional[str] = typer.Option(None, help="Run a single named scraper"),
    root: Optional[Path] = typer.Option(None, help="Repository root path"),
) -> None:
    """Scrape photography competitions, salons, awards, and exhibitions."""
    cfg = load_config(root_dir=root)
    repo = PhotoOpsRepo(cfg.db_file)
    summary = run_all_scrapers(repo=repo, cfg=cfg, only_source=None if (all_sources and not source) else source)
    export_catalog(repo, cfg.catalog_path)
    repo.close()

    table = Table(title="Scrape Summary")
    table.add_column("Source")
    table.add_column("Found", justify="right")
    table.add_column("Created", justify="right")
    table.add_column("Updated", justify="right")
    table.add_column("Error")
    for row in summary:
        table.add_row(
            str(row["source"]),
            str(row["found"]),
            str(row["created"]),
            str(row["updated"]),
            str(row["error"] or "-"),
        )
    console.print(table)


@app.command()
def match(
    limit: int = typer.Option(200, help="Max events to process"),
    profile: Optional[list[str]] = typer.Option(None, help="Filter matching to specific profile(s)"),
    avoid_reentry: Optional[bool] = typer.Option(
        None, "--avoid-reentry/--allow-reentry", help="Block photos already submitted under same salon patronage"
    ),
    root: Optional[Path] = typer.Option(None, help="Repository root path"),
) -> None:
    """Select candidate photos from the archive for each event."""
    cfg = load_config(root_dir=root)
    repo = PhotoOpsRepo(cfg.db_file)
    reentry_flag = cfg.selection.avoid_circuit_reentry if avoid_reentry is None else avoid_reentry
    res = match_all_events(
        repo=repo,
        submissions_dir=cfg.submissions_path,
        max_per_category=cfg.selection.max_candidates_per_category,
        limit_events=limit,
        profiles=profile,
        avoid_circuit_reentry=reentry_flag,
    )
    repo.close()
    console.print(
        f"Matched {res['events_matched']} events ({res['total_selections']} total selections)."
    )


@app.command()
def submit(
    event_slug: str,
    photo_id: int,
    category: str = "Open",
    fee_paid: float = 0.0,
    outcome: str = "pending",
    ref: str = "",
    root: Optional[Path] = typer.Option(None, help="Repository root path"),
) -> None:
    """Record a submission or outcome for a photo and event."""
    cfg = load_config(root_dir=root)
    repo = PhotoOpsRepo(cfg.db_file)
    ev = repo.get_event_by_slug(event_slug)
    if not ev:
        repo.close()
        console.print(f"[red]Event not found:[/red] {event_slug}")
        raise typer.Exit(code=1)
    sub_id = repo.record_submission(
        SubmissionRecord(
            event_id=ev.id,
            photo_id=photo_id,
            category=category,
            submitted_at="",
            fee_paid=fee_paid,
            confirmation_ref=ref,
            outcome=outcome,
        )
    )
    export_catalog(repo, cfg.catalog_path)
    repo.close()
    console.print(f"[green]Recorded submission #{sub_id}[/green] for {ev.title}")


@app.command()
def status(root: Optional[Path] = typer.Option(None, help="Repository root path")) -> None:
    """Show database counts for events, photos, selections, and submissions."""
    cfg = load_config(root_dir=root)
    repo = PhotoOpsRepo(cfg.db_file)
    st = repo.stats()
    repo.close()
    console.print(f"Events: {st['events_total']} | By type: {st['events_by_type']}")
    console.print(f"By source: {st['events_by_source']}")
    console.print(
        f"Photos: {st['photos_total']} | Selections: {st['selections_total']} | "
        f"Submissions: {st['submissions_total']}"
    )


@app.command()
def discover(
    max_candidates: int = typer.Option(12, help="Max new sites to probe per run"),
    root: Optional[Path] = typer.Option(None, help="Repository root path"),
) -> None:
    """Search for new photography competition/salon websites and ingest events."""
    cfg = load_config(root_dir=root)
    repo = PhotoOpsRepo(cfg.db_file)
    res = discover_new_sites(repo=repo, cfg=cfg, max_candidates=max_candidates)
    export_catalog(repo, cfg.catalog_path)
    repo.close()
    console.print(
        f"Discovered sites checked={res['sites_checked']}, active={res['sites_active']}, new_events={res['events_created']}"
    )


@app.command("export-pages")
def export_pages_cmd(root: Optional[Path] = typer.Option(None, help="Repository root path")) -> None:
    """Export static GitHub Pages site into docs/ without images."""
    cfg = load_config(root_dir=root)
    repo = PhotoOpsRepo(cfg.db_file)
    export_pages(repo, cfg.root_dir / "docs")
    repo.close()
    console.print(f"[green]Exported GitHub Pages site[/green] to {cfg.root_dir / 'docs'}")


@app.command()
def ui(
    port: int = typer.Option(8765, help="Local port for the web UI"),
    no_browser: bool = typer.Option(False, "--no-browser", help="Do not auto-open browser"),
    root: Optional[Path] = typer.Option(None, help="Repository root path"),
) -> None:
    """Launch the local SaaS-style web dashboard."""
    cfg = load_config(root_dir=root)
    console.print(f"Serving Photo Ops UI at [cyan]http://127.0.0.1:{port}[/cyan] (Ctrl+C to stop)")
    serve_ui(cfg=cfg, port=port, open_browser=not no_browser)


if __name__ == "__main__":
    app()
