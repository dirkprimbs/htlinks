"""Click statistics from Apache access logs.

Reads Common / Combined Log Format files (plain, .gz or .bz2) from a local
folder. Extra fields after the user agent, as some hosts append, are ignored.
A request counts as a click when its path is a known short name and the server
answered with a redirect.
"""

from __future__ import annotations

import bz2
import gzip
import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Iterator
from urllib.parse import unquote, urlsplit

LINE_RE = re.compile(
    r'^(?P<ip>\S+) \S+ \S+ \[(?P<time>[^\]]+)\] '
    r'"(?P<method>[A-Z]+) (?P<path>\S+)[^"]*" (?P<status>\d{3}) \S+'
    r'(?: "(?P<ref>(?:[^"\\]|\\.)*)" "(?P<ua>(?:[^"\\]|\\.)*)")?'
)
MONTHS = {m: i for i, m in enumerate(
    "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
BOT_RE = re.compile(
    r"bot\b|bot/|crawl|spider|slurp|preview|facebookexternalhit|embedly|"
    r"bitlybot|curl/|wget/|python-|go-http|java/|okhttp|httpclient|axios|"
    r"headless|monitor|scanner|checker|validator|feedfetcher|"
    # Fediverse and chat apps fetch every posted link for a preview card.
    r"mastodon|misskey|pleroma|akkoma|friendica|gotosocial|lemmy|sharkey|"
    r"firefish|calckey|iceshrimp|bluesky|cardyb|whatsapp|signal|skype|^-?$",
    re.IGNORECASE,
)


def parse_time(raw: str) -> datetime | None:
    # "04/Nov/2026:00:02:53 +0100" -- parsed by hand; strptime's %b is locale-bound.
    try:
        d, mon, rest = raw.split("/", 2)
        y, hh, mm, ss_tz = rest.split(":", 3)
        ss, tz = ss_tz.split(" ")
        sign = -1 if tz[0] == "-" else 1
        offset = timedelta(hours=int(tz[1:3]), minutes=int(tz[3:5])) * sign
        return datetime(int(y), MONTHS[mon], int(d), int(hh), int(mm), int(ss),
                        tzinfo=timezone(offset))
    except (ValueError, KeyError, IndexError):
        return None


def is_bot(ua: str | None) -> bool:
    # No user-agent field at all (Common Log Format): cannot tell, count it.
    return ua is not None and bool(BOT_RE.search(ua))


def _open(path: Path):
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    if path.suffix == ".bz2":
        return bz2.open(path, "rt", encoding="utf-8", errors="replace")
    return path.open("rt", encoding="utf-8", errors="replace")


def log_files(folder: str | Path, pattern: str | Iterable[str]) -> list[Path]:
    """Files in folder matching the pattern, or any of several patterns."""
    root = Path(folder).expanduser()
    if not root.is_dir():
        return []
    patterns = [pattern] if isinstance(pattern, str) else list(pattern)
    found: set[Path] = set()
    for pat in patterns:
        found.update(p for p in root.glob(pat) if p.is_file())
    return sorted(found)


def files_by_host(folder: str | Path, hosts: Iterable[str]) -> dict[Path, str]:
    """Which host each log file belongs to, judged by the host name in its file
    name (the hosting panel's per-domain logs). Files naming none are left out."""
    out: dict[Path, str] = {}
    for host in hosts:
        pattern = "*" + host.replace(".", "[._]") + "*"
        for path in log_files(folder, pattern):
            out.setdefault(path, host)
    return out


@dataclass
class SlugStats:
    slug: str
    clicks: int = 0           # human clicks (or all, with bots included)
    bots: int = 0
    visitors: set = field(default_factory=set)
    first: datetime | None = None
    last: datetime | None = None
    by_day: Counter = field(default_factory=Counter)
    referrers: Counter = field(default_factory=Counter)
    # Clicks per domain, when the logs could be told apart (see files_by_host).
    by_host: Counter = field(default_factory=Counter)

    @property
    def unique(self) -> int:
        return len(self.visitors)


@dataclass
class Report:
    stats: dict[str, SlugStats]
    files: int = 0
    lines: int = 0
    unparsed: int = 0
    start: datetime | None = None
    end: datetime | None = None
    not_found: Counter = field(default_factory=Counter)

    def ranked(self) -> list[SlugStats]:
        return sorted(self.stats.values(), key=lambda s: (-s.clicks, s.slug))

    @property
    def total(self) -> int:
        return sum(s.clicks for s in self.stats.values())


def _lines(files: Iterable[Path]) -> Iterator[tuple[Path, str]]:
    for path in files:
        with _open(path) as fh:
            for line in fh:
                yield path, line


def collect(
    files: Iterable[Path],
    slugs: Iterable[str],
    since: datetime | None = None,
    include_bots: bool = False,
    hosts: dict[Path, str] | None = None,
) -> Report:
    """Count clicks. hosts maps a log file to the domain it was written for,
    which fills SlugStats.by_host; files missing from it count without one."""
    files = list(files)
    if since is not None:
        # A file last written before the window opened cannot hold hits in it.
        cutoff = since.timestamp()
        files = [f for f in files if f.stat().st_mtime >= cutoff]
    keys = {s.lower(): s for s in slugs}
    report = Report({s: SlugStats(s) for s in keys.values()}, files=len(files))
    hosts = hosts or {}
    for path_, line in _lines(files):
        report.lines += 1
        m = LINE_RE.match(line)
        if not m:
            report.unparsed += 1
            continue
        when = parse_time(m["time"])
        if when is None:
            report.unparsed += 1
            continue
        if since is not None and when < since:
            continue
        if report.start is None or when < report.start:
            report.start = when
        if report.end is None or when > report.end:
            report.end = when
        path = unquote(m["path"].split("?", 1)[0]).strip("/").lower()
        status = int(m["status"])
        slug = keys.get(path)
        if slug is None:
            if status == 404 and path and "." not in path.rsplit("/", 1)[-1]:
                report.not_found[path] += 1
            continue
        if not 300 <= status < 400 or m["method"] not in ("GET", "HEAD"):
            continue
        ua = m["ua"]
        st = report.stats[slug]
        bot = m["method"] == "HEAD" or is_bot(ua)
        if bot:
            st.bots += 1
            if not include_bots:
                continue
        st.clicks += 1
        # IPs are often anonymised in logs; IP + user agent per day is a
        # rough, privacy-friendly visitor count.
        st.visitors.add(hashlib.sha1(f"{m['ip']}|{ua}|{when.date()}".encode()).hexdigest())
        st.by_day[when.date()] += 1
        if path_ in hosts:
            st.by_host[hosts[path_]] += 1
        if st.first is None or when < st.first:
            st.first = when
        if st.last is None or when > st.last:
            st.last = when
        ref = m["ref"]
        if ref and ref != "-":
            st.referrers[urlsplit(ref).hostname or ref] += 1
        else:
            st.referrers["(direct)"] += 1
    return report


def since_days(days: int | None) -> datetime | None:
    if not days:
        return None
    start = date.today() - timedelta(days=days - 1)
    return datetime(start.year, start.month, start.day).astimezone()
