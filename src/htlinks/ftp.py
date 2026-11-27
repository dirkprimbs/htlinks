"""FTP / FTPS transport for the files htlinks publishes: the .htaccess and the start page."""

from __future__ import annotations

import ftplib
import posixpath
import socket
import ssl
from contextlib import contextmanager
from io import BytesIO
from typing import Iterator

from .config import FTPSettings


class TransferError(Exception):
    pass


def _context(settings: FTPSettings) -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    if not settings.verify_tls:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


@contextmanager
def connect(settings: FTPSettings, password: str) -> Iterator[ftplib.FTP]:
    """Log in and change into remote_dir. Yields a connected ftplib.FTP."""
    if not settings.host:
        raise TransferError("No FTP host configured.")
    ftp: ftplib.FTP | None = None
    try:
        if settings.tls in ("require", "auto"):
            tls = ftplib.FTP_TLS(context=_context(settings), timeout=settings.timeout)
            try:
                tls.connect(settings.host, int(settings.port))
                tls.auth()
                tls.login(settings.user, password)
                tls.prot_p()
                ftp = tls
            except ftplib.error_perm as exc:
                # A 5xx answer to AUTH TLS means the server has no FTPS.
                # Only fall back if that is what happened and it is allowed.
                tls.close()
                if settings.tls == "require" or not str(exc).startswith(("500", "502", "504", "534")):
                    raise
        if ftp is None:
            ftp = ftplib.FTP(timeout=settings.timeout)
            ftp.connect(settings.host, int(settings.port))
            ftp.login(settings.user, password)
        ftp.set_pasv(bool(settings.passive))
        if settings.remote_dir and settings.remote_dir != ".":
            ftp.cwd(settings.remote_dir)
        yield ftp
    except ftplib.error_perm as exc:
        raise TransferError(f"FTP server refused: {exc}") from exc
    except (ftplib.Error, OSError, EOFError, ssl.SSLError) as exc:
        if isinstance(exc, (socket.timeout, TimeoutError)):
            raise TransferError(f"FTP connection to {settings.host} timed out.") from exc
        raise TransferError(f"FTP error: {exc}") from exc
    finally:
        if ftp is not None:
            try:
                ftp.quit()
            except Exception:
                ftp.close()


def _retrieve(ftp: ftplib.FTP, name: str) -> bytes | None:
    buf = BytesIO()
    try:
        ftp.retrbinary(f"RETR {name}", buf.write)
    except ftplib.error_perm as exc:
        if str(exc).startswith("550"):
            return None
        raise
    return buf.getvalue()


def download(settings: FTPSettings, password: str, name: str | None = None) -> bytes | None:
    """The remote file's bytes, or None if it does not exist. Default: the .htaccess."""
    with connect(settings, password) as ftp:
        return _retrieve(ftp, name or settings.remote_file)


def _ensure_remote_dirs(ftp: ftplib.FTP, remote_path: str) -> None:
    parent = posixpath.dirname(remote_path.lstrip("/"))
    if not parent or parent == ".":
        return
    cur = ""
    for part in parent.split("/"):
        if not part:
            continue
        cur = f"{cur}/{part}" if cur else part
        try:
            ftp.mkd(cur)
        except ftplib.error_perm:
            # 550 when the directory already exists; if it truly failed, STOR below will fail loudly.
            pass


def upload(settings: FTPSettings, password: str, data: bytes, name: str | None = None) -> None:
    """Upload via a temporary name and rename, so Apache never reads half a file."""
    name = name or settings.remote_file
    tmp = name + ".htlinks-upload"
    with connect(settings, password) as ftp:
        _ensure_remote_dirs(ftp, name)
        ftp.storbinary(f"STOR {tmp}", BytesIO(data))
        try:
            ftp.rename(tmp, name)
        except ftplib.error_perm:
            # Some servers will not rename over an existing file.
            try:
                ftp.delete(tmp)
            except ftplib.error_perm:
                pass
            ftp.storbinary(f"STOR {name}", BytesIO(data))
        written = _retrieve(ftp, name)
        if written != data:
            raise TransferError("Upload finished, but the file on the server does not match.")


def probe(settings: FTPSettings, password: str) -> dict:
    """Connection test for the setup screens."""
    with connect(settings, password) as ftp:
        secure = isinstance(ftp, ftplib.FTP_TLS)
        cwd = ftp.pwd()
        try:
            names = [posixpath.basename(n) for n in ftp.nlst()]
        except ftplib.error_perm:
            names = []
        # NLST often hides dotfiles, so ask for the file directly.
        try:
            ftp.voidcmd("TYPE I")
            size = ftp.size(settings.remote_file)
            exists = size is not None
        except ftplib.error_perm:
            exists = settings.remote_file in names
    return {"secure": secure, "cwd": cwd, "names": sorted(names), "exists": exists}
