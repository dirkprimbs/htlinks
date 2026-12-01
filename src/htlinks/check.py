"""Ask the live site whether each short link redirects where it should."""

from __future__ import annotations

import urllib.error
import urllib.request
from dataclasses import dataclass

from . import __version__
from .htaccess import Link


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


@dataclass
class CheckResult:
    slug: str
    ok: bool
    status: int | None
    location: str
    message: str


def check(short_url: str, link: Link, timeout: int = 15) -> CheckResult:
    req = urllib.request.Request(short_url, method="GET",
                                 headers={"User-Agent": f"htlinks-check/{__version__}"})
    try:
        with _opener.open(req, timeout=timeout) as resp:
            status, location = resp.status, resp.headers.get("Location", "")
    except urllib.error.HTTPError as exc:
        status, location = exc.code, exc.headers.get("Location", "") if exc.headers else ""
    except (urllib.error.URLError, OSError) as exc:
        return CheckResult(link.slug, False, None, "", f"request failed: {exc}")
    if status != link.code:
        return CheckResult(link.slug, False, status, location,
                           f"expected {link.code}, got {status}")
    if location != link.target:
        return CheckResult(link.slug, False, status, location,
                           f"redirects to {location or '(nothing)'}")
    return CheckResult(link.slug, True, status, location, "ok")


def check_host(base_url: str, timeout: int = 15) -> str | None:
    """Whether the domain answers at all (and, over https, with a valid
    certificate). None when it does, else the reason. Any HTTP status counts
    as an answer: the bare domain may well be a 403 without a start page."""
    req = urllib.request.Request(base_url, method="GET",
                                 headers={"User-Agent": f"htlinks-check/{__version__}"})
    try:
        with _opener.open(req, timeout=timeout):
            return None
    except urllib.error.HTTPError:
        return None
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        text = str(reason)
        if "CERTIFICATE_VERIFY_FAILED" in text or "certificate" in text.lower():
            return f"no valid certificate for this domain ({text})"
        return f"does not answer ({text})"
