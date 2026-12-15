"""Lightweight ThreadingHTTPServer serving the photo-ops SaaS dashboard and local photos."""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from photo_ops.archive import (
    create_folder,
    index_archive_dirs,
    move_photos,
    rename_folder,
    rename_photo,
    tag_untagged_photos,
)
from photo_ops.config import AppConfig
from photo_ops.db.exporter import export_catalog
from photo_ops.db.models import SubmissionRecord
from photo_ops.db.repo import PhotoOpsRepo
from photo_ops.scrapers import discover_new_sites, run_all_scrapers
from photo_ops.scrapers.discovery import add_and_probe_site
from photo_ops.scrapers.sources import SCRAPER_REGISTRY
from photo_ops.selector import match_all_events

UI_HTML_PATH = Path(__file__).parent / "index.html"


def serve_ui(cfg: AppConfig, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> None:
    job_state: dict[str, object] = {"running": False, "action": "", "message": "Idle", "logs": []}
    job_lock = threading.Lock()

    def _append_log(line: str) -> None:
        from datetime import datetime

        ts = datetime.now().strftime("%H:%M:%S")
        with job_lock:
            logs = list(job_state.get("logs") or [])
            logs.append(f"[{ts}] {line}")
            job_state["logs"] = logs[-120:]
            job_state["message"] = line

    def _run_background(action: str, options: dict[str, object] | None = None) -> None:
        opts = options or {}
        try:
            repo = PhotoOpsRepo(cfg.db_file)
            if action == "scrape":
                _append_log("Starting Scrape All...")
                summary = run_all_scrapers(repo=repo, cfg=cfg, progress_cb=_append_log)
                disc = discover_new_sites(repo=repo, cfg=cfg, max_candidates=8, progress_cb=_append_log)
                export_catalog(repo, cfg.catalog_path)
                total_found = sum(int(r["found"]) for r in summary)
                total_new = sum(int(r["created"]) for r in summary) + int(disc.get("events_created", 0))
                msg = (
                    f"Scrape done: {total_found} found ({total_new} new), "
                    f"discovered {disc.get('sites_active', 0)}/{disc.get('sites_checked', 0)} new sites"
                )
            elif action == "discover":
                _append_log("Searching for new photography sites...")
                disc = discover_new_sites(repo=repo, cfg=cfg, max_candidates=12, progress_cb=_append_log)
                export_catalog(repo, cfg.catalog_path)
                msg = (
                    f"Discovery done: {disc.get('sites_checked', 0)} sites checked, "
                    f"{disc.get('sites_active', 0)} active, {disc.get('events_created', 0)} new events"
                )
            elif action == "index":
                _append_log("Scanning local archive folders...")
                res = index_archive_dirs(
                    repo=repo,
                    dirs=cfg.archive.dirs,
                    extensions=cfg.archive.extensions,
                    min_long_edge_px=cfg.archive.min_long_edge_px,
                    root_dir=cfg.root_dir,
                )
                _append_log(f"Indexed {res['indexed']} photos. Running vision tagging...")
                vres = tag_untagged_photos(
                    repo=repo,
                    api_key=cfg.gemini_api_key if cfg.selection.prefer_vision_llm else None,
                    model=cfg.selection.gemini_model,
                    freellmapi_base_url=cfg.freellmapi_base_url,
                    freellmapi_api_key=cfg.freellmapi_api_key,
                    freellmapi_model=cfg.selection.freellmapi_model,
                    progress_cb=lambda done, total, fname: _append_log(f"Tagging {done}/{total}: {fname}"),
                )
                _append_log("Updating event matches...")
                mres = match_all_events(
                    repo=repo,
                    submissions_dir=cfg.submissions_path,
                    max_per_category=cfg.selection.max_candidates_per_category,
                    avoid_circuit_reentry=cfg.selection.avoid_circuit_reentry,
                )
                export_catalog(repo, cfg.catalog_path)
                msg = (
                    f"Index done: {res['indexed']} indexed, {vres['tagged']} tagged "
                    f"({vres.get('mode', 'local')}), {mres['total_selections']} matches"
                )
            elif action == "retag":
                def _on_prog(done: int, total: int, fname: str) -> None:
                    _append_log(f"Re-tagging {done}/{total}: {fname}")

                vres = tag_untagged_photos(
                    repo=repo,
                    api_key=cfg.gemini_api_key if cfg.selection.prefer_vision_llm else None,
                    model=cfg.selection.gemini_model,
                    freellmapi_base_url=cfg.freellmapi_base_url,
                    freellmapi_api_key=cfg.freellmapi_api_key,
                    freellmapi_model=cfg.selection.freellmapi_model,
                    force_retag=True,
                    progress_cb=_on_prog,
                )
                export_catalog(repo, cfg.catalog_path)
                msg = f"Re-tagged {vres['tagged']} photos ({vres.get('mode', 'local')})"
            elif action == "match":
                raw_profiles = opts.get("profiles") or []
                profiles = [str(p).strip() for p in raw_profiles if str(p).strip()] if isinstance(raw_profiles, list) else []
                avoid_reentry = bool(opts.get("avoid_circuit_reentry", cfg.selection.avoid_circuit_reentry))
                res = match_all_events(
                    repo=repo,
                    submissions_dir=cfg.submissions_path,
                    max_per_category=cfg.selection.max_candidates_per_category,
                    profiles=profiles or None,
                    avoid_circuit_reentry=avoid_reentry,
                )
                msg = f"Match done: {res['events_matched']} events ({res['total_selections']} selections)"
            else:
                msg = f"Unknown action: {action}"
            repo.close()
        except Exception as exc:
            msg = f"Error in {action}: {exc}"
        with job_lock:
            logs = list(job_state.get("logs") or [])
            logs.append(msg)
            job_state["logs"] = logs[-120:]
            job_state["running"] = False
            job_state["message"] = msg

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def _send_json(self, payload: object, status: int = 200) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/" or path == "/index.html":
                html = UI_HTML_PATH.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
                return

            if path == "/api/actions/status":
                with job_lock:
                    self._send_json(dict(job_state))
                return

            if path == "/api/archive/tree":
                archive_root = (cfg.root_dir / "archive").resolve()
                archive_root.mkdir(parents=True, exist_ok=True)
                folders = []
                for p in sorted([archive_root] + [d for d in archive_root.rglob("*") if d.is_dir()]):
                    rel = "" if p == archive_root else p.relative_to(archive_root).as_posix()
                    tag_file = p / ".tags.json"
                    tags: list[str] = []
                    if tag_file.exists():
                        try:
                            tags = json.loads(tag_file.read_text(encoding="utf-8"))
                        except Exception:
                            tags = []
                    folders.append({"path": rel, "name": p.name if rel else "archive (root)", "tags": tags})
                self._send_json({"folders": folders})
                return

            if path == "/api/overview":
                repo = PhotoOpsRepo(cfg.db_file)
                try:
                    repo.sanitize_false_free_events()
                    events = [e.model_dump(mode="json") for e in repo.list_events(limit=2000)]
                    photo_objs = repo.list_photos()
                    photos = [p.model_dump(mode="json") for p in photo_objs]
                    profiles = sorted({p.profile for p in photo_objs if p.profile})
                    submissions = repo.list_submissions()
                    builtin_sites = []
                    for sname, scls in SCRAPER_REGISTRY.items():
                        burl = getattr(scls, "base_url", "") or f"https://{sname}.local/"
                        dom = urlparse(burl).netloc.lower().removeprefix("www.") or sname
                        builtin_sites.append((burl, dom, f"{sname} (built-in)", sname))
                    repo.seed_builtin_sites(builtin_sites)
                    discovered_sites = repo.list_discovered_sites(limit=200)
                    stats = repo.stats()
                    sel_rows = repo.conn.execute(
                        """
                        SELECT s.*, p.filename, p.width, p.height, p.is_monochrome, p.quality_score,
                               p.profile, p.rel_folder, p.enabled
                        FROM selections s
                        JOIN photos p ON p.id = s.photo_id
                        ORDER BY s.event_id, s.category, s.rank
                        """
                    ).fetchall()
                    selections = [dict(r) for r in sel_rows]
                finally:
                    repo.close()
                self._send_json(
                    {
                        "stats": stats,
                        "events": events,
                        "photos": photos,
                        "profiles": profiles,
                        "selections": selections,
                        "submissions": submissions,
                        "discovered_sites": discovered_sites,
                    }
                )
                return

            if path.startswith("/api/photo/"):
                try:
                    photo_id = int(path.split("/")[-1])
                except ValueError:
                    self.send_error(HTTPStatus.BAD_REQUEST)
                    return
                repo = PhotoOpsRepo(cfg.db_file)
                try:
                    row = repo.conn.execute(
                        "SELECT file_path FROM photos WHERE id = ?", (photo_id,)
                    ).fetchone()
                finally:
                    repo.close()
                if not row:
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                img_path = Path(row["file_path"])
                if not img_path.exists():
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                ctype, _ = mimetypes.guess_type(str(img_path))
                data = img_path.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", ctype or "image/jpeg")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "public, max-age=3600")
                self.end_headers()
                self.wfile.write(data)
                return

            self.send_error(HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path.startswith("/api/actions/"):
                action = parsed.path.split("/")[-1]
                if action not in ("scrape", "discover", "index", "retag", "match"):
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                length = int(self.headers.get("Content-Length", "0") or 0)
                opts: dict[str, object] = {}
                if length > 0:
                    try:
                        opts = json.loads(self.rfile.read(length).decode("utf-8"))
                    except Exception:
                        opts = {}
                with job_lock:
                    if job_state["running"]:
                        self._send_json(
                            {"ok": False, "message": f"Busy: {job_state['action']} is running..."},
                            status=409,
                        )
                        return
                    job_state["running"] = True
                    job_state["action"] = action
                    job_state["message"] = f"Running {action}..."
                    job_state["logs"] = [f"Started {action}..."]
                threading.Thread(target=_run_background, args=(action, opts), daemon=True).start()
                self._send_json({"ok": True, "action": action}, status=202)
                return

            if parsed.path == "/api/submissions":
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                data = json.loads(raw.decode("utf-8"))
                repo = PhotoOpsRepo(cfg.db_file)
                try:
                    sub_id = repo.record_submission(
                        SubmissionRecord(
                            event_id=int(data["event_id"]),
                            photo_id=int(data["photo_id"]),
                            category=str(data.get("category", "Open")),
                            submitted_at="",
                            fee_paid=float(data.get("fee_paid", 0.0)),
                            confirmation_ref=str(data.get("confirmation_ref", "")),
                            outcome=str(data.get("outcome", "pending")),
                            notes=str(data.get("notes", "")),
                        )
                    )
                finally:
                    repo.close()
                self._send_json({"id": sub_id, "ok": True}, status=201)
                return

            if parsed.path == "/api/archive/folders":
                length = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(length).decode("utf-8"))
                rel = str(data.get("path", "")).strip().strip("/\\")
                if not rel or ".." in rel:
                    self._send_json({"ok": False, "message": "Invalid folder path"}, status=400)
                    return
                archive_root = (cfg.root_dir / "archive").resolve()
                target = (archive_root / rel).resolve()
                if not str(target).startswith(str(archive_root)):
                    self._send_json({"ok": False, "message": "Path outside archive"}, status=400)
                    return
                target.mkdir(parents=True, exist_ok=True)
                tags = [str(t).strip().lower() for t in data.get("tags", []) if str(t).strip()]
                if tags:
                    (target / ".tags.json").write_text(json.dumps(tags, indent=2), encoding="utf-8")
                self._send_json({"ok": True, "path": rel}, status=201)
                return

            if parsed.path == "/api/archive/files":
                length = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(length).decode("utf-8"))
                rel_folder = str(data.get("folder", "")).strip().strip("/\\")
                filename = Path(str(data.get("filename", "upload.jpg"))).name
                b64 = str(data.get("data_base64", ""))
                if "," in b64:
                    b64 = b64.split(",", 1)[1]
                archive_root = (cfg.root_dir / "archive").resolve()
                target_dir = (archive_root / rel_folder).resolve() if rel_folder else archive_root
                if not str(target_dir).startswith(str(archive_root)) or ".." in rel_folder:
                    self._send_json({"ok": False, "message": "Invalid folder"}, status=400)
                    return
                target_dir.mkdir(parents=True, exist_ok=True)
                dest = target_dir / filename
                dest.write_bytes(base64.b64decode(b64))
                repo = PhotoOpsRepo(cfg.db_file)
                try:
                    index_archive_dirs(
                        repo=repo,
                        dirs=cfg.archive.dirs,
                        extensions=cfg.archive.extensions,
                        min_long_edge_px=cfg.archive.min_long_edge_px,
                        root_dir=cfg.root_dir,
                    )
                    export_catalog(repo, cfg.catalog_path)
                finally:
                    repo.close()
                self._send_json({"ok": True, "filename": filename}, status=201)
                return

            if parsed.path.startswith("/api/archive/retag/"):
                try:
                    photo_id = int(parsed.path.split("/")[-1])
                except ValueError:
                    self._send_json({"ok": False, "message": "Invalid photo id"}, status=400)
                    return
                repo = PhotoOpsRepo(cfg.db_file)
                try:
                    vres = tag_untagged_photos(
                        repo=repo,
                        api_key=cfg.gemini_api_key if cfg.selection.prefer_vision_llm else None,
                        model=cfg.selection.gemini_model,
                        freellmapi_base_url=cfg.freellmapi_base_url,
                        freellmapi_api_key=cfg.freellmapi_api_key,
                        freellmapi_model=cfg.selection.freellmapi_model,
                        force_retag=True,
                        photo_ids=[photo_id],
                    )
                    export_catalog(repo, cfg.catalog_path)
                    updated = repo.get_photo(photo_id)
                finally:
                    repo.close()
                self._send_json({"ok": True, "mode": vres.get("mode", "local"), "photo": updated.model_dump(mode="json") if updated else None})
                return

            if parsed.path == "/api/archive/tags":
                length = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(length).decode("utf-8"))
                photo_id = int(data["photo_id"])
                tags = [str(t).strip().lower() for t in data.get("tags", []) if str(t).strip()]
                repo = PhotoOpsRepo(cfg.db_file)
                try:
                    repo.conn.execute(
                        "UPDATE photos SET tags_json = ? WHERE id = ?",
                        (json.dumps(list(dict.fromkeys(tags))), photo_id),
                    )
                    repo.conn.commit()
                finally:
                    repo.close()
                self._send_json({"ok": True})
                return

            if parsed.path == "/api/archive/open-explorer":
                length = int(self.headers.get("Content-Length", "0") or 0)
                data = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
                photo_id = data.get("photo_id")
                target_file: Path | None = None
                if photo_id is not None:
                    repo = PhotoOpsRepo(cfg.db_file)
                    try:
                        row = repo.conn.execute(
                            "SELECT file_path FROM photos WHERE id = ?", (int(photo_id),)
                        ).fetchone()
                    finally:
                        repo.close()
                    if not row:
                        self._send_json({"ok": False, "message": "Photo not found"}, status=404)
                        return
                    target_file = Path(row["file_path"]).resolve()
                    target = target_file.parent
                else:
                    rel = str(data.get("folder", "")).strip().strip("/\\")
                    archive_root = (cfg.root_dir / "archive").resolve()
                    archive_root.mkdir(parents=True, exist_ok=True)
                    target = (archive_root / rel).resolve() if rel else archive_root
                    if ".." in rel or (target != archive_root and archive_root not in target.parents):
                        self._send_json({"ok": False, "message": "Invalid folder"}, status=400)
                        return
                    target.mkdir(parents=True, exist_ok=True)
                try:
                    if sys.platform.startswith("win"):
                        import ctypes
                        import time

                        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
                        user32.AllowSetForegroundWindow(-1)
                        if target_file is not None and target_file.exists():
                            subprocess.Popen(["explorer.exe", "/select,", str(target_file)])
                        else:
                            subprocess.Popen(["explorer.exe", str(target)])
                        time.sleep(0.35)
                        hwnd = user32.FindWindowW("CabinetWClass", None)
                        if hwnd:
                            user32.ShowWindow(hwnd, 9)
                            user32.SetForegroundWindow(hwnd)
                    elif sys.platform == "darwin":
                        if target_file is not None and target_file.exists():
                            subprocess.Popen(["open", "-R", str(target_file)])
                        else:
                            subprocess.Popen(["open", str(target)])
                    else:
                        subprocess.Popen(["xdg-open", str(target)])
                except Exception as exc:
                    self._send_json({"ok": False, "message": str(exc)}, status=500)
                    return
                self._send_json({"ok": True, "path": str(target_file or target)})
                return

            if parsed.path == "/api/archive/folders/rename":
                length = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(length).decode("utf-8"))
                archive_root = (cfg.root_dir / "archive").resolve()
                repo = PhotoOpsRepo(cfg.db_file)
                try:
                    new_rel = rename_folder(repo, archive_root, str(data.get("path", "")), str(data.get("new_name", "")))
                    export_catalog(repo, cfg.catalog_path)
                except Exception as exc:
                    self._send_json({"ok": False, "message": str(exc)}, status=400)
                    return
                finally:
                    repo.close()
                self._send_json({"ok": True, "path": new_rel})
                return

            if parsed.path == "/api/archive/files/rename":
                length = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(length).decode("utf-8"))
                repo = PhotoOpsRepo(cfg.db_file)
                try:
                    new_fn = rename_photo(repo, int(data["photo_id"]), str(data.get("new_name", "")))
                    export_catalog(repo, cfg.catalog_path)
                except Exception as exc:
                    self._send_json({"ok": False, "message": str(exc)}, status=400)
                    return
                finally:
                    repo.close()
                self._send_json({"ok": True, "filename": new_fn})
                return

            if parsed.path == "/api/archive/move":
                length = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(length).decode("utf-8"))
                archive_root = (cfg.root_dir / "archive").resolve()
                photo_ids = [int(x) for x in data.get("photo_ids", [])]
                target_folder = str(data.get("target_folder", ""))
                repo = PhotoOpsRepo(cfg.db_file)
                try:
                    moved = move_photos(repo, archive_root, photo_ids, target_folder)
                    export_catalog(repo, cfg.catalog_path)
                except Exception as exc:
                    self._send_json({"ok": False, "message": str(exc)}, status=400)
                    return
                finally:
                    repo.close()
                self._send_json({"ok": True, "moved": moved})
                return

            if parsed.path.startswith("/api/events/") and parsed.path.endswith("/refetch"):
                try:
                    event_id = int(parsed.path.split("/")[3])
                except (ValueError, IndexError):
                    self._send_json({"ok": False, "message": "Invalid event id"}, status=400)
                    return
                repo = PhotoOpsRepo(cfg.db_file)
                try:
                    ev = repo.get_event(event_id)
                    if not ev:
                        self._send_json({"ok": False, "message": "Event not found"}, status=404)
                        return
                    from bs4 import BeautifulSoup
                    from photo_ops.scrapers.date_fee_parser import (
                        parse_acceptance_rate,
                        parse_categories,
                        parse_country,
                        parse_deadline,
                        parse_fee,
                        parse_prizes_awards,
                    )
                    from photo_ops.scrapers.fetcher import PageFetcher

                    fetcher = PageFetcher(
                        cache_dir=cfg.cache_path,
                        timeout_seconds=cfg.scraping.timeout_seconds,
                        max_retries=1,
                        use_playwright_fallback=cfg.scraping.use_playwright_fallback,
                    )
                    try:
                        html = fetcher.get_html(ev.url, use_cache=False)
                        if not html or len(html) < 500:
                            html = fetcher.get_html(ev.url, use_cache=False, force_browser=True)
                    finally:
                        fetcher.close()

                    if html:
                        text = " ".join(BeautifulSoup(html, "lxml").get_text(" ", strip=True).split())[:6000]
                        fee_amt, fee_cur, is_free = parse_fee(text)
                        repo.update_event_fields(
                            event_id,
                            {
                                "deadline": parse_deadline(text) or ev.deadline,
                                "country": parse_country(text) or ev.country,
                                "entry_fee_amount": fee_amt if fee_amt is not None else ev.entry_fee_amount,
                                "entry_fee_currency": fee_cur or ev.entry_fee_currency,
                                "is_free": is_free if is_free is not None else ev.is_free,
                                "prizes_awards": parse_prizes_awards(text) or ev.prizes_awards,
                                "acceptance_rate": parse_acceptance_rate(text, patronage=ev.patronage, ev_type=ev.event_type) or ev.acceptance_rate,
                                "categories": parse_categories(text) or ev.categories,
                            },
                        )
                        export_catalog(repo, cfg.catalog_path)
                    updated = repo.get_event(event_id)
                    self._send_json({"ok": True, "event": updated.model_dump(mode="json") if updated else None})
                finally:
                    repo.close()
                return

            if parsed.path.startswith("/api/events/") and parsed.path.endswith("/edit"):
                try:
                    event_id = int(parsed.path.split("/")[3])
                except (ValueError, IndexError):
                    self._send_json({"ok": False, "message": "Invalid event id"}, status=400)
                    return
                length = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(length).decode("utf-8"))
                repo = PhotoOpsRepo(cfg.db_file)
                try:
                    repo.update_event_fields(event_id, data)
                    export_catalog(repo, cfg.catalog_path)
                finally:
                    repo.close()
                self._send_json({"ok": True})
                return

            if parsed.path == "/api/sites":
                length = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(length).decode("utf-8"))
                repo = PhotoOpsRepo(cfg.db_file)
                try:
                    res = add_and_probe_site(repo, cfg, str(data.get("url", "")))
                    export_catalog(repo, cfg.catalog_path)
                except Exception as exc:
                    self._send_json({"ok": False, "message": str(exc)}, status=400)
                    return
                finally:
                    repo.close()
                self._send_json({"ok": True, **res}, status=201)
                return

            if parsed.path == "/api/archive/enable":
                length = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(length).decode("utf-8"))
                photo_ids = [int(x) for x in data.get("photo_ids", [])]
                enabled = bool(data.get("enabled", True))
                repo = PhotoOpsRepo(cfg.db_file)
                try:
                    for pid in photo_ids:
                        repo.set_photo_enabled(pid, enabled)
                    export_catalog(repo, cfg.catalog_path)
                finally:
                    repo.close()
                self._send_json({"ok": True, "enabled": enabled})
                return

            self.send_error(HTTPStatus.NOT_FOUND)

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/api/archive/folders":
                length = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(length).decode("utf-8"))
                rel = str(data.get("path", "")).strip().strip("/\\")
                if not rel or ".." in rel:
                    self._send_json({"ok": False, "message": "Cannot delete archive root"}, status=400)
                    return
                archive_root = (cfg.root_dir / "archive").resolve()
                target = (archive_root / rel).resolve()
                if not str(target).startswith(str(archive_root)) or target == archive_root:
                    self._send_json({"ok": False, "message": "Invalid folder"}, status=400)
                    return
                if target.exists():
                    shutil.rmtree(target)
                repo = PhotoOpsRepo(cfg.db_file)
                try:
                    index_archive_dirs(
                        repo=repo,
                        dirs=cfg.archive.dirs,
                        extensions=cfg.archive.extensions,
                        min_long_edge_px=cfg.archive.min_long_edge_px,
                        root_dir=cfg.root_dir,
                    )
                    export_catalog(repo, cfg.catalog_path)
                finally:
                    repo.close()
                self._send_json({"ok": True})
                return

            if parsed.path.startswith("/api/sites/"):
                try:
                    site_id = int(parsed.path.split("/")[-1])
                except ValueError:
                    self._send_json({"ok": False}, status=400)
                    return
                repo = PhotoOpsRepo(cfg.db_file)
                try:
                    repo.delete_discovered_site(site_id)
                finally:
                    repo.close()
                self._send_json({"ok": True})
                return

            if parsed.path.startswith("/api/archive/files/"):
                try:
                    photo_id = int(parsed.path.split("/")[-1])
                except ValueError:
                    self._send_json({"ok": False}, status=400)
                    return
                repo = PhotoOpsRepo(cfg.db_file)
                try:
                    row = repo.conn.execute("SELECT file_path FROM photos WHERE id = ?", (photo_id,)).fetchone()
                    if row:
                        p = Path(row["file_path"])
                        if p.exists():
                            p.unlink()
                        repo.conn.execute("DELETE FROM photos WHERE id = ?", (photo_id,))
                        repo.conn.commit()
                    export_catalog(repo, cfg.catalog_path)
                finally:
                    repo.close()
                self._send_json({"ok": True})
                return

            self.send_error(HTTPStatus.NOT_FOUND)

    server = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}"
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
