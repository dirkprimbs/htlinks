"""Preview image helpers for start-page links: OG image lookup and screenshots.

Both helpers are stdlib-only. Screenshots shell out to a local Chromium/Chrome
binary when one is installed.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

USER_AGENT = "htlinks/0.2 (+https://github.com/dirkprimbs/htlinks)"
MAX_HTML_BYTES = 262_144

_META_PRIORITY = (
    "og:image:secure_url",
    "og:image",
    "twitter:image",
    "twitter:image:src",
)


class _OGParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found: dict[str, str] = {}
        self.done = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "body":
            self.done = True
            return
        if t != "meta":
            return
        mapping = {k.lower(): (v or "").strip() for k, v in attrs if k}
        key = (mapping.get("property") or mapping.get("name") or "").lower()
        content = mapping.get("content", "")
        if key in _META_PRIORITY and content and key not in self.found:
            self.found[key] = content


def extract_og_image(html_text: str, base_url: str) -> str | None:
    """Parse HTML and return the best resolved http(s) preview image URL, or None."""
    parser = _OGParser()
    try:
        parser.feed(html_text)
    except Exception:
        pass
    for key in _META_PRIORITY:
        raw = parser.found.get(key)
        if not raw:
            continue
        resolved = urljoin(base_url, raw)
        parts = urlsplit(resolved)
        if parts.scheme in ("http", "https") and parts.netloc:
            return resolved
    return None


def fetch_og_image(url: str, timeout: int = 10) -> str | None:
    """Fetch a URL and return its og:image / twitter:image URL, or None on miss/error."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    req = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1",
        },
    )
    try:
        with urlopen(req, timeout=timeout) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if ctype and "html" not in ctype and "xml" not in ctype:
                return None
            raw = resp.read(MAX_HTML_BYTES)
            final_url = resp.geturl() or url
            charset = resp.headers.get_content_charset() or "utf-8"
            text = raw.decode(charset, errors="replace")
    except Exception:
        return None
    return extract_og_image(text, final_url)


def safe_preview_filename(slug: str) -> str:
    """Turn a link slug into a safe filename inside previews/."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", slug.strip().strip("/")).strip("-.")
    return f"{cleaned or 'link'}.png"


def find_browser() -> str | None:
    """Return path to a Chromium/Chrome executable for headless screenshots, or None."""
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    mac_chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if mac_chrome.exists():
        return str(mac_chrome)
    return None


def capture_screenshot(
    url: str,
    dest: Path,
    *,
    width: int = 1280,
    height: int = 800,
    timeout: int = 25,
) -> Path:
    """Capture a 16:10 headless browser screenshot of url to dest."""
    browser = find_browser()
    if not browser:
        raise RuntimeError(
            "No Chromium/Chrome browser found on PATH. Install Google Chrome or Chromium to capture screenshots."
        )
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        f"--window-size={width},{height}",
        "--virtual-time-budget=4000",
        f"--screenshot={dest}",
        url,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if res.returncode != 0 or not dest.exists() or dest.stat().st_size == 0:
        detail = (res.stderr or res.stdout or "").strip().splitlines()[-1:] or ["unknown error"]
        raise RuntimeError(f"Screenshot failed: {detail[0]}")
    return dest
