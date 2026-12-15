"""HTTP and Playwright page fetcher with local disk caching."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import httpx

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


class PageFetcher:
    def __init__(
        self,
        cache_dir: Path,
        timeout_seconds: int = 25,
        max_retries: int = 2,
        use_playwright_fallback: bool = True,
    ) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout_seconds
        self.max_retries = max_retries
        self.use_playwright_fallback = use_playwright_fallback
        self._client = httpx.Client(
            headers=DEFAULT_HEADERS,
            timeout=timeout_seconds,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def _cache_file(self, url: str) -> Path:
        key = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
        return self.cache_dir / f"{key}.html"

    def get_html(self, url: str, use_cache: bool = False, force_browser: bool = False) -> str:
        cache_path = self._cache_file(url)
        if use_cache and cache_path.exists():
            return cache_path.read_text(encoding="utf-8", errors="ignore")

        html = ""
        if not force_browser:
            for attempt in range(self.max_retries + 1):
                try:
                    resp = self._client.get(url)
                    if resp.status_code == 200 and len(resp.text) > 500:
                        html = resp.text
                        break
                    if resp.status_code in (403, 429, 503):
                        break
                except httpx.HTTPError:
                    time.sleep(0.8 * (attempt + 1))

        if not html and self.use_playwright_fallback:
            html = self._fetch_playwright(url)

        if html:
            cache_path.write_text(html, encoding="utf-8", errors="ignore")
        return html

    def _fetch_playwright(self, url: str) -> str:
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                context = browser.new_context(user_agent=DEFAULT_HEADERS["User-Agent"])
                page = context.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=self.timeout * 1000)
                page.wait_for_timeout(1500)
                content = page.content()
                browser.close()
                return content
        except Exception:
            return ""
