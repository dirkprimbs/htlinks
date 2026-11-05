"""Add htlinks to the application menu (Linux / freedesktop desktops)."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

ICON = Path(__file__).with_name("icon.svg")


def _data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def desktop_file() -> Path | None:
    if not sys.platform.startswith("linux"):
        return None
    return _data_home() / "applications" / "htlinks.desktop"


def install() -> list[Path]:
    entry = desktop_file()
    if entry is None:
        raise RuntimeError("A menu entry can only be installed on Linux desktops.")
    beside = Path(sys.argv[0]).resolve().with_name("htlinks-gui")
    exe = str(beside) if beside.exists() else shutil.which("htlinks-gui")
    exec_line = f'"{exe}"' if exe else f'"{sys.executable}" -m htlinks gui'
    icon = _data_home() / "icons" / "hicolor" / "scalable" / "apps" / "htlinks.svg"
    icon.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ICON, icon)
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=htlinks\n"
        "GenericName=Short link manager\n"
        "Comment=Manage short links kept in an .htaccess file\n"
        f"Exec={exec_line}\n"
        "Icon=htlinks\n"
        "Terminal=false\n"
        "Categories=Network;WebDevelopment;\n"
        "StartupWMClass=htlinks\n",
        encoding="utf-8",
    )
    return [entry, icon]


def uninstall() -> list[Path]:
    removed = []
    entry = desktop_file()
    for path in (entry, _data_home() / "icons" / "hicolor" / "scalable" / "apps" / "htlinks.svg"):
        if path is not None and path.exists():
            path.unlink()
            removed.append(path)
    return removed
