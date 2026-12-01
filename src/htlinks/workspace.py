"""The local working copy and its synchronisation with the server.

The working folder holds:

    .htaccess              the local copy you edit (name configurable)
    .htlinks-state.json    fingerprint of the version last synced with the server
    backups/               every version replaced by a pull or push

The fingerprint is what makes uploads safe: before pushing, htlinks fetches
the server copy and refuses to overwrite it if it changed since the last sync
(someone edited it in a hosting panel, say), unless forced.

If the start page is switched on (see page.py), index.html is published along
with the .htaccess. It is generated, so there is no working copy of it; the
state file remembers the fingerprint of the version last published.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import config as config_mod
from . import ftp as ftp_mod
from . import page as page_mod
from .config import Config
from .htaccess import Document, Link, skeleton

STATE_FILE = ".htlinks-state.json"
_FETCH = object()  # push(): download the server copy first


class SyncConflict(Exception):
    def __init__(self, message: str, diff: str = ""):
        super().__init__(message)
        self.diff = diff


class PageConflict(SyncConflict):
    """The server has an index.html that htlinks did not write."""


def fingerprint(data: bytes | None) -> str:
    return "" if data is None else hashlib.sha256(data).hexdigest()


@dataclass
class InitResult:
    action: str            # "downloaded", "local", "skeleton"
    adoptable: list[Link]  # redirect rules found outside the managed block
    links: int


class Workspace:
    def __init__(
        self,
        cfg: Config,
        download: Callable[[], bytes | None] | None = None,
        upload: Callable[[bytes], None] | None = None,
        download_page: Callable[[], bytes | None] | None = None,
        upload_page: Callable[[bytes], None] | None = None,
        upload_asset: Callable[[str, bytes], None] | None = None,
    ):
        self.cfg = cfg
        self._download = download or (lambda: ftp_mod.download(cfg.ftp, config_mod.get_password(cfg)))
        self._upload = upload or (lambda data: ftp_mod.upload(cfg.ftp, config_mod.get_password(cfg), data))
        self._download_page = download_page or (
            lambda: ftp_mod.download(cfg.ftp, config_mod.get_password(cfg), cfg.page.file))
        self._upload_page = upload_page or (
            lambda data: ftp_mod.upload(cfg.ftp, config_mod.get_password(cfg), data, cfg.page.file))
        self._upload_asset = upload_asset or (
            lambda rel, data: ftp_mod.upload(cfg.ftp, config_mod.get_password(cfg), data, rel))

    # -- paths ---------------------------------------------------------------
    @property
    def root(self) -> Path:
        return self.cfg.work_path

    @property
    def file(self) -> Path:
        return self.root / self.cfg.local_file

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def previews(self) -> Path:
        return self.root / "previews"

    # -- local file ----------------------------------------------------------
    def exists(self) -> bool:
        return self.file.exists()

    def read_bytes(self) -> bytes:
        return self.file.read_bytes()

    def load(self) -> Document:
        if not self.file.exists():
            raise FileNotFoundError(
                f"{self.file} does not exist yet. Run setup or 'htlinks pull' first."
            )
        return Document.parse(self.read_bytes().decode("utf-8"))

    def save(self, doc: Document) -> None:
        self._write(doc.render().encode("utf-8"))

    def _write(self, data: bytes) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_name(self.file.name + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(self.file)

    # -- sync state ----------------------------------------------------------
    def _state(self) -> dict:
        try:
            return json.loads((self.root / STATE_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _update_state(self, **values) -> None:
        state = {**self._state(), **values, "at": datetime.now().isoformat(timespec="seconds")}
        (self.root / STATE_FILE).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")

    def _set_synced(self, data: bytes) -> None:
        self._update_state(synced=fingerprint(data))

    def last_sync(self) -> str:
        return self._state().get("at", "")

    def has_local_changes(self) -> bool:
        """True if the .htaccess, start page, or preview assets differ from what was last published."""
        if not self.exists():
            return False
        return self.htaccess_changed() or self.page_changed() or bool(self.pending_assets())

    def htaccess_changed(self) -> bool:
        return fingerprint(self.read_bytes()) != self._state().get("synced")

    def page_changed(self) -> bool:
        try:
            page = self.page_bytes()
        except ValueError:  # a broken block; push reports it
            return False
        return page is not None and fingerprint(page) != self._state().get("page")

    def local_preview_assets(self) -> dict[str, bytes]:
        """Local files under work_dir/previews/ referenced by listed links."""
        if not self.cfg.page.enabled or not self.exists():
            return {}
        try:
            links = self.load().links
        except ValueError:
            return {}
        assets: dict[str, bytes] = {}
        previews_root = self.previews.resolve()
        for link in page_mod.listed(links):
            img = link.image.strip()
            if not img.startswith("/previews/"):
                continue
            rel = img.lstrip("/")
            candidate = (self.root / rel).resolve()
            if candidate.parent == previews_root and candidate.is_file():
                assets[rel] = candidate.read_bytes()
        return assets

    def pending_assets(self) -> dict[str, bytes]:
        synced = self._state().get("assets") or {}
        return {
            rel: data
            for rel, data in self.local_preview_assets().items()
            if synced.get(rel) != fingerprint(data)
        }

    def _backup(self, data: bytes, label: str, name: str | None = None) -> Path:
        self.backups.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        name = self.cfg.local_file if name is None else "-" + name
        path = self.backups / f"{stamp}-{label}{name}"
        n = 1
        while path.exists():
            n += 1
            path = self.backups / f"{stamp}-{label}-{n}{name}"
        path.write_bytes(data)
        self._prune()
        return path

    def _prune(self) -> None:
        keep = max(int(self.cfg.keep_backups), 1)
        old = sorted(p for p in self.backups.iterdir() if p.is_file())
        for p in old[:-keep]:
            p.unlink()

    # -- operations ----------------------------------------------------------
    def initialize(self) -> InitResult:
        """First run: use the server's file if there is one, else build one."""
        remote = self._download()
        if remote is not None:
            if self.exists() and self.read_bytes() != remote:
                self._backup(self.read_bytes(), "local")
            self._write(remote)
            self._set_synced(remote)
            action = "downloaded"
        elif self.exists():
            action = "local"
        else:
            self._write(skeleton(self.cfg.base_url, self.cfg.aliases).encode("utf-8"))
            action = "skeleton"
        doc = self.load()
        return InitResult(action, doc.adoptable(), len(doc.links))

    def adopt(self) -> list[Link]:
        doc = self.load()
        moved = doc.adopt()
        if moved:
            self.save(doc)
        return moved

    def pull(self, force: bool = False) -> bool:
        """Replace the local copy with the server's. False if the server has none."""
        remote = self._download()
        if remote is None:
            return False
        if self.exists():
            local = self.read_bytes()
            if local == remote:
                self._set_synced(remote)
                return True
            if self.has_local_changes() and not force:
                raise SyncConflict(
                    "You have local changes that were never published. "
                    "Publish them first, or force the pull to discard them "
                    "(the local copy is kept in backups/).",
                    diff_text(remote, local, "server", "local"),
                )
            self._backup(local, "local")
        self._write(remote)
        self._set_synced(remote)
        return True

    def preview_push(self) -> tuple[bytes | None, bytes]:
        return self._download(), self.read_bytes()

    # -- start page ----------------------------------------------------------
    def page_bytes(self) -> bytes | None:
        """The start page for the current links and settings; None if it is switched off."""
        if not self.cfg.page.enabled or not self.exists():
            return None
        return page_mod.render(self.cfg, self.load().links).encode("utf-8")

    def preview_page(self) -> tuple[bytes | None, bytes | None]:
        """(page on the server, page to publish); (None, None) if it is switched off."""
        local = self.page_bytes()
        if local is None:
            return None, None
        return self._download_page(), local

    def push(
        self,
        force: bool = False,
        remote: "bytes | None | object" = _FETCH,
        page_remote: "bytes | None | object" = _FETCH,
        replace_page: bool = False,
    ) -> bool:
        """Upload the local copy, and the start page if it is switched on.

        False if the server already had exactly this. Pass remote= and
        page_remote= the server copies you just showed the user (from
        preview_push and preview_page) to avoid downloading them twice.

        Nothing is uploaded unless everything may be: a .htaccess that changed
        on the server (SyncConflict, overridden by force) or an index.html
        htlinks did not write (PageConflict, overridden by replace_page) stops
        the whole publish.
        """
        local = self.read_bytes()
        Document.parse(local.decode("utf-8"))  # refuse to upload a broken block
        if remote is _FETCH:
            remote = self._download()
        send = remote != local
        if send and remote is not None and fingerprint(remote) != self._state().get("synced") and not force:
            raise SyncConflict(
                "The file on the server changed since your last sync. "
                "Pull it and redo your edits, or force the upload to overwrite it "
                "(the server copy is kept in backups/).",
                diff_text(remote, local, "server", "local"),
            )

        page = self.page_bytes()
        send_page = False
        if page is not None:
            if page_remote is _FETCH:
                page_remote = self._download_page()
            send_page = page_remote != page
            if send_page and page_remote is not None and not page_mod.is_ours(page_remote) and not replace_page:
                name = self.cfg.page.file
                raise PageConflict(
                    f"The server already has a {name} that was not made by htlinks. "
                    "Replace it explicitly, or switch the start page off "
                    "(the server copy is kept in backups/).",
                    diff_text(page_remote, page, f"{name} on the server", f"{name} from htlinks"),
                )

        if send:
            if remote is not None:
                self._backup(remote, "server")
            self._upload(local)
        self._set_synced(local)
        sent_assets = False
        if page is not None:
            pending = self.pending_assets()
            if pending:
                synced_assets = dict(self._state().get("assets") or {})
                for rel, data in pending.items():
                    self._upload_asset(rel, data)
                    synced_assets[rel] = fingerprint(data)
                self._update_state(assets=synced_assets)
                sent_assets = True
            if send_page:
                if page_remote is not None:
                    self._backup(page_remote, "server", self.cfg.page.file)
                self._upload_page(page)
            self._update_state(page=fingerprint(page))
        return send or send_page or sent_assets


def diff_text(a: bytes | None, b: bytes, a_name: str, b_name: str) -> str:
    old = (a or b"").decode("utf-8", "replace").splitlines(keepends=True)
    new = b.decode("utf-8", "replace").splitlines(keepends=True)
    return "".join(difflib.unified_diff(old, new, a_name, b_name))
