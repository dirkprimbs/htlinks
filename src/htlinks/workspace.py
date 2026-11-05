"""The local working copy and its synchronisation with the server.

The working folder holds:

    .htaccess              the local copy you edit (name configurable)
    .htlinks-state.json    fingerprint of the version last synced with the server
    backups/               every version replaced by a pull or push

The fingerprint is what makes uploads safe: before pushing, htlinks fetches
the server copy and refuses to overwrite it if it changed since the last sync
(someone edited it in a hosting panel, say), unless forced.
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
from .config import Config
from .htaccess import Document, Link, skeleton

STATE_FILE = ".htlinks-state.json"
_FETCH = object()  # push(): download the server copy first


class SyncConflict(Exception):
    def __init__(self, message: str, diff: str = ""):
        super().__init__(message)
        self.diff = diff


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
    ):
        self.cfg = cfg
        self._download = download or (lambda: ftp_mod.download(cfg.ftp, config_mod.get_password(cfg)))
        self._upload = upload or (lambda data: ftp_mod.upload(cfg.ftp, config_mod.get_password(cfg), data))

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

    def _set_synced(self, data: bytes) -> None:
        state = {"synced": fingerprint(data), "at": datetime.now().isoformat(timespec="seconds")}
        (self.root / STATE_FILE).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")

    def last_sync(self) -> str:
        return self._state().get("at", "")

    def has_local_changes(self) -> bool:
        if not self.exists():
            return False
        return fingerprint(self.read_bytes()) != self._state().get("synced")

    def _backup(self, data: bytes, label: str) -> Path:
        self.backups.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = self.backups / f"{stamp}-{label}{self.cfg.local_file}"
        n = 1
        while path.exists():
            n += 1
            path = self.backups / f"{stamp}-{label}-{n}{self.cfg.local_file}"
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
            self._write(skeleton(self.cfg.base_url).encode("utf-8"))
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

    def push(self, force: bool = False, remote: "bytes | None | object" = _FETCH) -> bool:
        """Upload the local copy. False if the server already had exactly this.

        Pass remote= the server copy you just showed the user (from
        preview_push) to avoid downloading it twice.
        """
        local = self.read_bytes()
        Document.parse(local.decode("utf-8"))  # refuse to upload a broken block
        if remote is _FETCH:
            remote = self._download()
        if remote == local:
            self._set_synced(local)
            return False
        synced = self._state().get("synced")
        if remote is not None and fingerprint(remote) != synced and not force:
            raise SyncConflict(
                "The file on the server changed since your last sync. "
                "Pull it and redo your edits, or force the upload to overwrite it "
                "(the server copy is kept in backups/).",
                diff_text(remote, local, "server", "local"),
            )
        if remote is not None:
            self._backup(remote, "server")
        self._upload(local)
        self._set_synced(local)
        return True


def diff_text(a: bytes | None, b: bytes, a_name: str, b_name: str) -> str:
    old = (a or b"").decode("utf-8", "replace").splitlines(keepends=True)
    new = b.decode("utf-8", "replace").splitlines(keepends=True)
    return "".join(difflib.unified_diff(old, new, a_name, b_name))
