"""Settings: where they live, what they hold, how the FTP password is kept.

The config file is plain JSON in the platform's per-user config directory.
Nothing in it is required to live anywhere particular: point HTLINKS_CONFIG at
another file to run several independent setups side by side.
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from urllib.parse import urlsplit

APP = "htlinks"
# Other domains a site can answer on besides base_url. Enough for the cases
# htlinks is meant for, and small enough for a row of buttons in the app.
MAX_ALIASES = 3
PASSWORD_ENV = "HTLINKS_FTP_PASSWORD"


def config_dir() -> Path:
    env = os.environ.get("HTLINKS_CONFIG_DIR")
    if env:
        return Path(env).expanduser()
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / APP


def config_path() -> Path:
    env = os.environ.get("HTLINKS_CONFIG")
    return Path(env).expanduser() if env else config_dir() / "config.json"


@dataclass
class FTPSettings:
    host: str = ""
    port: int = 21
    user: str = ""
    # Only used when password_store == "file". With "keyring" the password
    # sits in the OS keychain; with "env" it is read from HTLINKS_FTP_PASSWORD.
    password: str = ""
    password_store: str = "file"
    # require: FTPS or nothing.  auto: FTPS if the server offers it.
    # off: plain FTP (sends the password in clear text).
    tls: str = "require"
    verify_tls: bool = True
    passive: bool = True
    # Folder on the server that holds the site's .htaccess (the docroot).
    remote_dir: str = "/"
    remote_file: str = ".htaccess"
    timeout: int = 30


@dataclass
class LogSettings:
    # Local folder with Apache access logs (plain or .gz). Empty = no stats.
    dir: str = ""
    # Glob for the files that belong to this site; several may be given,
    # separated by commas. Empty = derive one from each host name in base_url
    # and aliases (dots match "." or "_").
    pattern: str = ""
    exclude_bots: bool = True


@dataclass
class PageSettings:
    # Publish a start page (index.html) next to the .htaccess.
    enabled: bool = False
    file: str = "index.html"
    # Brand label in the top bar. Empty = home_label or the host name.
    brand: str = ""
    # Heading and browser title. Empty = the host name.
    title: str = ""
    # A sentence or two under the heading.
    intro: str = ""
    # "Home" link in the top bar / footer, e.g. your main website. Empty label = its host.
    home_url: str = ""
    home_label: str = ""
    # Optional top navigation menu items: [{"label": "Apps", "url": "https://..."}].
    nav_links: list[dict[str, str]] = field(default_factory=list)
    # Email address or URL behind the "Contact" link. Empty = no link.
    contact: str = ""
    # Footer link to the htlinks source code.
    source_link: bool = True
    # Automatically look up og:image when listing a link without a custom image.
    auto_og_image: bool = True


@dataclass
class Config:
    base_url: str = ""
    # Other addresses that serve the same .htaccess (another domain pointed at
    # the same folder), e.g. ["https://example.net/"]. Every link works on all
    # of them; base_url is the one htlinks hands out by default.
    aliases: list[str] = field(default_factory=list)
    work_dir: str = ""
    local_file: str = ".htaccess"
    default_code: int = 302
    keep_backups: int = 30
    # Show the changes and ask before every upload. Off = publish right away.
    review_before_publish: bool = True
    # Desktop app colours: "system", "light" or "dark".
    appearance: str = "system"
    ftp: FTPSettings = field(default_factory=FTPSettings)
    logs: LogSettings = field(default_factory=LogSettings)
    page: PageSettings = field(default_factory=PageSettings)

    # -- derived -----------------------------------------------------------
    @property
    def host(self) -> str:
        return urlsplit(self.base_url).hostname or ""

    @property
    def base_urls(self) -> list[str]:
        """base_url first, then each alias; one per host name, all ending in '/'.
        At most MAX_ALIASES aliases count; any beyond that are ignored."""
        scheme = urlsplit(self.base_url).scheme or "https"
        out: list[str] = []
        seen: set[str] = set()
        for raw in [self.base_url, *self.aliases]:
            url = normalize_base_url(raw, scheme)
            host = urlsplit(url).hostname if url else None
            if host and host not in seen:
                seen.add(host)
                out.append(url)
        return out[:MAX_ALIASES + 1]

    @property
    def hosts(self) -> list[str]:
        """Every host name the links answer on, base_url's first."""
        return [urlsplit(u).hostname or "" for u in self.base_urls]

    @property
    def work_path(self) -> Path:
        return Path(self.work_dir).expanduser()

    @property
    def log_patterns(self) -> list[str]:
        if self.logs.pattern.strip():
            return split_patterns(self.logs.pattern)
        return [default_log_pattern(h) for h in self.hosts] or ["*"]

    @property
    def log_pattern(self) -> str:
        """The patterns as one line, as shown and edited in settings."""
        return ", ".join(self.log_patterns)

    def short_url(self, slug: str, host: str | None = None) -> str:
        """The short URL on base_url, or on the given host if it is one of the aliases."""
        base = self.base_url if self.base_url.endswith("/") else self.base_url + "/"
        if host:
            want = host.lower().strip()
            base = next((u for u in self.base_urls if urlsplit(u).hostname == want), base)
        return base + slug

    def short_urls(self, slug: str) -> list[str]:
        return [u + slug for u in self.base_urls] or [self.short_url(slug)]

    def is_complete(self) -> bool:
        return bool(self.base_url and self.work_dir and self.ftp.host and self.ftp.user)

    # -- persistence -------------------------------------------------------
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Config":
        def build(kind, raw):
            names = {f.name for f in fields(kind)}
            return kind(**{k: v for k, v in (raw or {}).items() if k in names})

        top = {k: v for k, v in data.items() if k not in ("ftp", "logs", "page")}
        cfg = build(cls, top)
        cfg.ftp = build(FTPSettings, data.get("ftp"))
        cfg.logs = build(LogSettings, data.get("logs"))
        cfg.page = build(PageSettings, data.get("page"))
        return cfg


def normalize_base_url(raw: str, scheme: str = "https") -> str:
    """'example.net' or 'https://Example.net' -> 'https://example.net/'. Empty if unusable."""
    raw = (raw or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = f"{scheme}://{raw}"
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return ""
    path = parts.path if parts.path.endswith("/") else parts.path + "/"
    netloc = parts.hostname + (f":{parts.port}" if parts.port else "")
    return f"{parts.scheme}://{netloc}{path}"


def parse_aliases(text: str) -> list[str]:
    """Aliases as typed in a settings field: separated by commas, spaces or new lines."""
    return [a for a in re.split(r"[\s,]+", text or "") if a]


def split_patterns(text: str) -> list[str]:
    return [p.strip() for p in (text or "").split(",") if p.strip()]


def default_log_pattern(host: str) -> str:
    if not host:
        return "*"
    # Hosting providers name per-site logs after the domain, often with the
    # dots turned into underscores (access_log_example_com_2026-01-01.gz).
    return "*" + host.replace(".", "[._]") + "*"


def load(path: Path | None = None) -> Config | None:
    path = path or config_path()
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as fh:
        return Config.from_dict(json.load(fh))


def save(cfg: Config, path: Path | None = None) -> Path:
    """Write the config readable by the owner only (it may hold a password)."""
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = cfg.to_dict()
    if cfg.ftp.password_store != "file":
        data["ftp"]["password"] = ""
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


# -- password handling ------------------------------------------------------

def keyring_available() -> bool:
    try:
        import keyring  # noqa: F401
    except Exception:
        return False
    return True


def _keyring_account(ftp: FTPSettings) -> str:
    return f"{ftp.user}@{ftp.host}"


def get_password(cfg: Config) -> str:
    env = os.environ.get(PASSWORD_ENV)
    if env:
        return env
    if cfg.ftp.password_store == "keyring":
        import keyring

        return keyring.get_password(APP, _keyring_account(cfg.ftp)) or ""
    return cfg.ftp.password


def set_password(cfg: Config, password: str) -> None:
    """Remember the password according to cfg.ftp.password_store."""
    if cfg.ftp.password_store == "keyring":
        import keyring

        keyring.set_password(APP, _keyring_account(cfg.ftp), password)
        cfg.ftp.password = ""
    elif cfg.ftp.password_store == "file":
        cfg.ftp.password = password
    else:
        cfg.ftp.password = ""
