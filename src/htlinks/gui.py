"""Desktop app (Qt 6 / PySide6). Start with `htlinks-gui` or `htlinks gui`."""

from __future__ import annotations

import copy
import dataclasses
import shutil
import sys
import tempfile
import threading
import webbrowser
from datetime import timedelta
from pathlib import Path
from string import Template
from urllib.parse import urlsplit

from PySide6.QtCore import (QAbstractTableModel, QModelIndex, QObject, QPointF, QRectF,
                            QSortFilterProxyModel, Qt, QTimer, Signal)
from PySide6.QtGui import (QAction, QColor, QIcon, QFont, QFontDatabase, QFontMetrics, QGuiApplication,
                           QKeySequence,
                           QIntValidator, QPainter, QPainterPath, QPalette, QSyntaxHighlighter, QTextCharFormat)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox,
                               QDialog, QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
                               QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy,
                               QSplitter, QStackedWidget, QStyle, QStyledItemDelegate, QTableView,
                               QVBoxLayout, QWidget)

from . import __version__
from . import config as config_mod
from . import ftp as ftp_mod
from . import logstats
from . import page as page_mod
from . import preview as preview_mod
from .config import Config
from .htaccess import CODE_HELP, CODES, Link, LinkError, random_slug, validate
from .workspace import PageConflict, SyncConflict, Workspace, diff_text

# -----------------------------------------------------------------------------
# Look and feel
# -----------------------------------------------------------------------------

THEMES = {
    "light": dict(
        bg="#f5f5f3", surface="#ffffff", surface2="#efeeeb", hover="#e8e7e3", border="#dedcd7",
        text="#141413", text2="#5f5e5a", text3="#8a8984", accent="#2a78d6", accent_hover="#256abf",
        accent_text="#ffffff", accent_soft="#dbe8f9", ok="#0a7d0a", ok_soft="#e1f2e1",
        warn="#9a6200", warn_soft="#fbefd6", danger="#c53b3b", danger_soft="#fbe3e3",
        grid="#e9e8e4",
    ),
    "dark": dict(
        bg="#18181a", surface="#212124", surface2="#2a2a2e", hover="#323236", border="#38383d",
        text="#efefec", text2="#a9a8a2", text3="#7c7b76", accent="#3987e5", accent_hover="#5598e7",
        accent_text="#ffffff", accent_soft="#1d3557", ok="#5bc45b", ok_soft="#1f3321",
        warn="#e0a63a", warn_soft="#3a2e17", danger="#ef6f6f", danger_soft="#3d2224",
        grid="#2e2e32",
    ),
}

QSS = Template("""
* { outline: 0; }
QWidget { color: $text; }
QMainWindow, QDialog, #page { background: $bg; }
QLabel { background: transparent; }
QLabel[role="title"] { font-size: 17pt; font-weight: 600; }
QLabel[role="h2"] { font-size: 13pt; font-weight: 600; }
QLabel[role="muted"] { color: $text2; }
QLabel[role="faint"] { color: $text3; }
QLabel[role="caps"] { color: $text3; font-size: 8pt; font-weight: 600; letter-spacing: 1px; }
QLabel[role="big"] { font-size: 20pt; font-weight: 600; }

#card { background: $surface; border: 1px solid $border; border-radius: 12px; }
#sidebar { background: $surface; border-right: 1px solid $border; }
#divider { background: $border; max-height: 1px; min-height: 1px; border: none; }

QPushButton {
    background: $surface; border: 1px solid $border; border-radius: 8px;
    padding: 6px 14px; min-height: 20px;
}
QPushButton:hover { background: $hover; }
QPushButton:pressed { background: $surface2; }
QPushButton:disabled { color: $text3; background: $surface; border-color: $grid; }
QPushButton[kind="primary"] { background: $accent; color: $accent_text; border: 1px solid $accent; font-weight: 600; }
QPushButton[kind="primary"]:hover { background: $accent_hover; border-color: $accent_hover; }
QPushButton[kind="primary"]:disabled { background: $surface2; color: $text3; border-color: $border; }
QPushButton[kind="ghost"] { background: transparent; border: 1px solid transparent; color: $text2; }
QPushButton[kind="ghost"]:hover { background: $hover; color: $text; }
QPushButton[kind="danger"] { background: transparent; border: 1px solid transparent; color: $danger; }
QPushButton[kind="danger"]:hover { background: $danger_soft; }
QPushButton[kind="seg"] {
    background: transparent; border: none; border-radius: 6px; padding: 4px 10px; color: $text2; min-height: 16px;
}
QPushButton[kind="seg"]:hover { color: $text; }
QPushButton[kind="seg"]:checked { background: $surface; color: $text; font-weight: 600; }
#segments { background: $surface2; border-radius: 8px; }

QLineEdit, QComboBox, QPlainTextEdit {
    background: $surface; border: 1px solid $border; border-radius: 8px; padding: 6px 10px;
    selection-background-color: $accent; selection-color: $accent_text;
}
QLineEdit:focus, QComboBox:focus { border: 1px solid $accent; }
QLineEdit:disabled { color: $text3; background: $surface2; }
QComboBox::drop-down { border: none; width: 26px; }
QComboBox::down-arrow { image: url("$chevron"); width: 12px; height: 12px; }
QComboBox QAbstractItemView {
    background: $surface; border: 1px solid $border; selection-background-color: $accent_soft;
    selection-color: $text; padding: 4px;
}
QCheckBox { spacing: 8px; }
QCheckBox::indicator {
    width: 16px; height: 16px; border-radius: 4px; border: 1px solid $border; background: $surface;
}
QCheckBox::indicator:hover { border-color: $accent; }
QCheckBox::indicator:checked { background: $accent; border-color: $accent; image: url("$check"); }
QCheckBox:disabled { color: $text3; }

QTableView {
    background: $surface; border: 1px solid $border; border-radius: 12px; gridline-color: transparent;
    selection-background-color: $accent_soft; selection-color: $text;
}
QTableView::item { border-bottom: 1px solid $grid; padding-left: 12px; }
QTableView::item:selected { background: $accent_soft; }
QTableView::item:hover:!selected { background: $surface2; }
QHeaderView { background: transparent; }
QHeaderView::section {
    background: $surface; color: $text3; border: none; border-bottom: 1px solid $border;
    padding: 10px 12px; font-size: 8pt; font-weight: 600;
}
QTableCornerButton::section { background: $surface; border: none; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 4px 2px; }
QScrollBar::handle:vertical { background: $border; border-radius: 3px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: $text3; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px 4px; }
QScrollBar::handle:horizontal { background: $border; border-radius: 3px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QScrollArea { background: transparent; border: none; }
#scrollbody { background: transparent; }

QSplitter::handle { background: transparent; width: 12px; }
QMenu { background: $surface; border: 1px solid $border; border-radius: 8px; padding: 4px; }
QMenu::item { padding: 6px 18px; border-radius: 6px; }
QMenu::item:selected { background: $accent_soft; }
QMenu::separator { height: 1px; background: $border; margin: 4px 8px; }
QToolTip { background: $surface; color: $text; border: 1px solid $border; padding: 4px 8px; }

#pill { border-radius: 10px; padding: 3px 12px; font-weight: 600; font-size: 9pt; }
#pill[state="clean"] { background: $ok_soft; color: $ok; }
#pill[state="dirty"] { background: $warn_soft; color: $warn; }
#pill[state="busy"] { background: $surface2; color: $text2; }

#banner { border-radius: 8px; padding: 8px 12px; }
#banner[kind="ok"] { background: $ok_soft; color: $ok; }
#banner[kind="warn"] { background: $warn_soft; color: $warn; }
#banner[kind="error"] { background: $danger_soft; color: $danger; }
#banner[kind="info"] { background: $surface2; color: $text2; }

#step { color: $text3; padding: 8px 12px; border-radius: 8px; }
#step:hover { background: $hover; color: $text; }
#step[state="current"] { background: $accent_soft; color: $text; font-weight: 600; }
#step[state="done"] { color: $text2; }

#toast { background: $text; color: $bg; border-radius: 8px; padding: 8px 16px; font-weight: 600; }
""")


def system_prefers_dark(app: QApplication) -> bool:
    scheme = app.styleHints().colorScheme()
    if scheme == Qt.ColorScheme.Dark:
        return True
    if scheme == Qt.ColorScheme.Light:
        return False
    # Some desktops only publish their preference through the XDG portal.
    if sys.platform.startswith("linux"):
        try:
            from PySide6.QtDBus import QDBusConnection, QDBusInterface

            iface = QDBusInterface("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                                   "org.freedesktop.portal.Settings", QDBusConnection.sessionBus())
            reply = iface.call("ReadOne", "org.freedesktop.appearance", "color-scheme")
            args = reply.arguments()
            if args:
                value = args[0]
                value = value.variant() if hasattr(value, "variant") else value
                return int(value) == 1
        except Exception:
            pass
    return app.palette().color(QPalette.Window).lightness() < 128


def _assets(t: dict) -> dict:
    """Small SVGs the style sheet refers to (check mark, combo box chevron)."""
    import tempfile

    folder = Path(tempfile.gettempdir()) / f"htlinks-assets-{__version__}"
    folder.mkdir(exist_ok=True)
    svgs = {
        "check": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M3.5 8.5l3 3 6-7" '
                 f'fill="none" stroke="{t["accent_text"]}" stroke-width="2" stroke-linecap="round" '
                 f'stroke-linejoin="round"/></svg>',
        "chevron": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M4 6l4 4 4-4" '
                   f'fill="none" stroke="{t["text2"]}" stroke-width="1.8" stroke-linecap="round" '
                   f'stroke-linejoin="round"/></svg>',
    }
    out = {}
    for name, svg in svgs.items():
        path = folder / f"{name}-{t['accent_text'][1:]}-{t['text2'][1:]}.svg"
        if not path.exists():
            path.write_text(svg, encoding="utf-8")
        out[name] = path.as_posix()
    return out


def apply_theme(app: QApplication, appearance: str) -> dict:
    dark = system_prefers_dark(app) if appearance not in ("light", "dark") else appearance == "dark"
    t = dict(THEMES["dark" if dark else "light"])
    t.update(_assets(t))
    app.setStyle("Fusion")
    pal = QPalette()
    for role, key in ((QPalette.Window, "bg"), (QPalette.Base, "surface"), (QPalette.AlternateBase, "surface2"),
                      (QPalette.Button, "surface"), (QPalette.Text, "text"), (QPalette.WindowText, "text"),
                      (QPalette.ButtonText, "text"), (QPalette.Highlight, "accent"),
                      (QPalette.HighlightedText, "accent_text"), (QPalette.PlaceholderText, "text3"),
                      (QPalette.ToolTipBase, "surface"), (QPalette.ToolTipText, "text"),
                      (QPalette.Mid, "border"), (QPalette.Midlight, "hover"), (QPalette.Link, "accent")):
        pal.setColor(role, QColor(t[key]))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(t["text3"]))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor(t["text3"]))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(t["text3"]))
    app.setPalette(pal)
    app.setStyleSheet(QSS.substitute(t))
    return t


def pick_font(app: QApplication) -> None:
    """Use the desktop font, but avoid the tiny generic fallback some desktops leave Qt with."""
    font = QFontDatabase.systemFont(QFontDatabase.GeneralFont)
    if sys.platform.startswith("linux") and font.family().lower() in ("sans serif", "sans", ""):
        available = set(QFontDatabase.families())
        for family in ("Inter", "Noto Sans", "Cantarell", "Ubuntu", "Fira Sans", "DejaVu Sans"):
            if family in available:
                font.setFamily(family)
                break
    if font.pointSizeF() < 10:
        font.setPointSizeF(10)
    app.setFont(font)


def label(text="", role=None, wrap=False, selectable=False) -> QLabel:
    lab = QLabel(text)
    if role:
        lab.setProperty("role", role)
    lab.setWordWrap(wrap)
    if selectable:
        lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lab


def button(text, kind=None, slot=None, tip=None) -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


def repolish(widget, **props):
    for k, v in props.items():
        widget.setProperty(k, v)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def divider() -> QFrame:
    f = QFrame()
    f.setObjectName("divider")
    return f


def _auto_patterns(cfg: Config) -> str:
    """The log file patterns derived from the site's domains, as one line."""
    return ", ".join(config_mod.default_log_pattern(h) for h in cfg.hosts) or "*"


def breakable(text: str) -> str:
    """Let long URLs wrap in a QLabel by offering break points after / ? & =."""
    out = text
    for ch in "/?&=#":
        out = out.replace(ch, ch + "​")
    return out


# -----------------------------------------------------------------------------
# Background work
# -----------------------------------------------------------------------------

class _Relay(QObject):
    finished = Signal(object, object)


class Tasks(QObject):
    """Run blocking calls off the UI thread; results come back as Qt signals."""

    busy_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.running: list[str] = []

    def run(self, work, done, text="Working", error=None):
        relay = _Relay(self)
        self.running.append(text)
        self.busy_changed.emit(text)

        def finished(value, exc):
            self.running.remove(text)
            self.busy_changed.emit(self.running[-1] if self.running else "")
            relay.deleteLater()
            if exc is None:
                done(value)
            elif error is not None:
                error(exc)
            else:
                show_error(self.parent(), exc)

        relay.finished.connect(finished, Qt.QueuedConnection)

        def target():
            try:
                relay.finished.emit(work(), None)
            except Exception as exc:  # handed to the UI thread
                relay.finished.emit(None, exc)

        threading.Thread(target=target, daemon=True).start()


def show_error(parent, exc: Exception) -> None:
    QMessageBox.critical(parent, "htlinks", str(exc) or exc.__class__.__name__)


def ask(parent, title, text, yes="Yes", no="Cancel", danger=False) -> bool:
    box = QMessageBox(parent)
    box.setWindowTitle("htlinks")
    box.setText(f"<b>{title}</b>")
    box.setInformativeText(text)
    box.setIcon(QMessageBox.Warning if danger else QMessageBox.Question)
    ok = box.addButton(yes, QMessageBox.AcceptRole)
    box.addButton(no, QMessageBox.RejectRole)
    box.setDefaultButton(ok)
    box.exec()
    return box.clickedButton() is ok


class Toast(QLabel):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("toast")
        self.hide()
        self.timer = QTimer(self, singleShot=True, timeout=self.hide)

    def show_message(self, text, ms=1800):
        self.setText(text)
        self.adjustSize()
        p = self.parentWidget()
        self.move((p.width() - self.width()) // 2, p.height() - self.height() - 28)
        self.raise_()
        self.show()
        self.timer.start(ms)


# -----------------------------------------------------------------------------
# Setup / settings dialog
# -----------------------------------------------------------------------------

STORE_LABELS = {
    "file": "Settings file (readable only by you)",
    "keyring": "System keyring",
    "env": f"Environment variable {config_mod.PASSWORD_ENV}",
}
TLS_LABELS = {
    "require": "FTPS required (recommended)",
    "auto": "FTPS when available, else plain FTP",
    "off": "Plain FTP (password travels unencrypted)",
}
APPEARANCE = {"system": "Follow the system", "light": "Light", "dark": "Dark"}


class StepLabel(QLabel):
    """A sidebar entry you can click to jump to that page."""

    clicked = Signal()

    def __init__(self, text):
        super().__init__(text, objectName="step")
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)


class SetupDialog(QDialog):
    def __init__(self, parent, cfg: Config | None, first_run: bool):
        super().__init__(parent)
        self.first_run = first_run
        self.base = copy.deepcopy(cfg) if cfg else Config()
        self.result_config: Config | None = None
        self.tasks = Tasks(self)
        self.setWindowTitle("Set up htlinks" if first_run else "Settings")
        self.setMinimumSize(860, 660)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QFrame(objectName="sidebar")
        side.setFixedWidth(210)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(16, 24, 16, 16)
        sl.addWidget(label("htlinks", "h2"))
        sl.addWidget(label("Welcome" if first_run else "Settings", "muted"))
        sl.addSpacing(20)
        names = ["Your site", "Server access", "Statistics", "Start page"] + (["Finish"] if first_run else [])
        self.step_labels = []
        for i, name in enumerate(names):
            lab = StepLabel(f"{i + 1}   {name}" if first_run else name)
            lab.clicked.connect(lambda i=i: self.goto(i))
            sl.addWidget(lab)
            self.step_labels.append(lab)
        sl.addStretch()
        sl.addWidget(label(f"Version {__version__}", "faint"))
        root.addWidget(side)

        main = QVBoxLayout()
        main.setContentsMargins(32, 28, 32, 24)
        main.setSpacing(16)
        self.stack = QStackedWidget()
        main.addWidget(self.stack, 1)
        bar = QHBoxLayout()
        self.busy = label("", "muted")
        bar.addWidget(self.busy)
        bar.addStretch()
        self.back_btn = button("Back", slot=self.back)
        self.cancel_btn = button("Cancel", "ghost", self.reject)
        self.next_btn = button("Next", "primary", self.next)
        self.next_btn.setDefault(True)
        bar.addWidget(self.cancel_btn)
        bar.addWidget(self.back_btn)
        bar.addWidget(self.next_btn)
        main.addLayout(bar)
        root.addLayout(main, 1)

        self.stack.addWidget(self._page_site())
        self.stack.addWidget(self._page_server())
        self.stack.addWidget(self._page_logs())
        self.stack.addWidget(self._page_start())
        if first_run:
            self.stack.addWidget(self._page_finish())
        self.tasks.busy_changed.connect(lambda t: self.busy.setText(f"{t} …" if t else ""))
        self._base_changed()
        self.show_page(0)

    # -- page builders -------------------------------------------------------
    def _page(self, title, intro):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(label(title, "title"))
        if intro:
            lay.addWidget(label(intro, "muted", wrap=True))
        lay.addSpacing(14)
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        lay.addLayout(form)
        lay.addStretch()
        return page, form, lay

    @staticmethod
    def _hint(form, text):
        form.addRow("", label(text, "faint", wrap=True))

    def _with_browse(self, edit: QLineEdit, title: str) -> QWidget:
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(edit, 1)

        def pick():
            start = str(Path(edit.text() or Path.home()).expanduser())
            chosen = QFileDialog.getExistingDirectory(self, title, start)
            if chosen:
                edit.setText(chosen)

        h.addWidget(button("Choose…", slot=pick))
        return box

    def _page_site(self):
        c = self.base
        page, form, _ = self._page(
            "Your short-link site",
            "The address your short links start with, and a folder on this computer where htlinks "
            "keeps its working copy of .htaccess and backups.")
        self.e_base = QLineEdit(c.base_url, placeholderText="https://example.com/")
        form.addRow("Base URL", self.e_base)
        self.e_alias = QLineEdit(", ".join(c.aliases), placeholderText="Optional: example.net, another.example")
        form.addRow("Also answers at", self.e_alias)
        self.base_preview = label("", "faint", wrap=True)
        form.addRow("", self.base_preview)
        self._hint(form, f"Up to {config_mod.MAX_ALIASES} other domains pointed at the same folder on the "
                         "server. Every link works on all of them; pick the one to copy in the main window.")
        self.e_work = QLineEdit(c.work_dir, placeholderText="Folder for the working copy")
        form.addRow("Working folder", self._with_browse(self.e_work, "Working folder"))
        self.c_code = QComboBox()
        for code in CODES:
            self.c_code.addItem(f"{code} – {CODE_HELP[code]}", code)
        self.c_code.setCurrentIndex(CODES.index(c.default_code) if c.default_code in CODES else 1)
        form.addRow("New links use", self.c_code)
        self.c_look = QComboBox()
        for key, text in APPEARANCE.items():
            self.c_look.addItem(text, key)
        self.c_look.setCurrentIndex(list(APPEARANCE).index(c.appearance) if c.appearance in APPEARANCE else 0)
        form.addRow("Appearance", self.c_look)
        self.k_review = QCheckBox("Show the changes and ask before publishing",
                                  checked=c.review_before_publish)
        form.addRow("Publishing", self.k_review)
        self._hint(form, "Untick to upload right away when you press Publish. htlinks still stops "
                         "if the file on the server was changed elsewhere.")
        self.e_base.textChanged.connect(self._base_changed)
        self.e_alias.textChanged.connect(self._base_changed)
        return page

    def _page_server(self):
        f = self.base.ftp
        page, form, _ = self._page(
            "Server access",
            "How htlinks reaches your web space. It only ever reads and writes the .htaccess file "
            "in the folder you name here, and the start page if you switch that on.")
        self.e_host = QLineEdit(f.host, placeholderText="ftp.example.com")
        self.s_port = QLineEdit(str(f.port))
        self.s_port.setValidator(QIntValidator(1, 65535, self.s_port))
        self.s_port.setFixedWidth(80)
        hp = QWidget()
        h = QHBoxLayout(hp)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.e_host, 1)
        h.addSpacing(8)
        h.addWidget(label("Port", "muted"))
        h.addWidget(self.s_port)
        form.addRow("Host", hp)
        self.e_user = QLineEdit(f.user)
        form.addRow("User", self.e_user)
        self.e_pass = QLineEdit(config_mod.get_password(self.base) if self.base.ftp.host else "")
        self.e_pass.setEchoMode(QLineEdit.Password)
        form.addRow("Password", self.e_pass)
        self.c_store = QComboBox()
        for key, text in STORE_LABELS.items():
            if key != "keyring" or config_mod.keyring_available():
                self.c_store.addItem(text, key)
        self.c_store.setCurrentIndex(max(0, self.c_store.findData(f.password_store)))
        form.addRow("Keep password in", self.c_store)
        self.c_tls = QComboBox()
        for key, text in TLS_LABELS.items():
            self.c_tls.addItem(text, key)
        self.c_tls.setCurrentIndex(max(0, self.c_tls.findData(f.tls)))
        form.addRow("Security", self.c_tls)
        checks = QWidget()
        ch = QHBoxLayout(checks)
        ch.setContentsMargins(0, 0, 0, 0)
        self.k_verify = QCheckBox("Verify certificate", checked=f.verify_tls)
        self.k_passive = QCheckBox("Passive mode", checked=f.passive)
        ch.addWidget(self.k_verify)
        ch.addSpacing(16)
        ch.addWidget(self.k_passive)
        ch.addStretch()
        form.addRow("", checks)
        self.e_rdir = QLineEdit(f.remote_dir, placeholderText="/")
        form.addRow("Folder on server", self.e_rdir)
        self._hint(form, "The site's document root as this FTP account sees it, often / or the domain name.")
        self.e_rfile = QLineEdit(f.remote_file)
        self.e_rfile.setMaximumWidth(200)
        form.addRow("File name", self.e_rfile)
        test = QHBoxLayout()
        test.addWidget(button("Test connection", slot=self.test_connection))
        test.addStretch()
        form.addRow("", test)
        self.banner = QLabel(objectName="banner", wordWrap=True)
        self.banner.hide()
        form.addRow("", self.banner)
        return page

    def _page_logs(self):
        lg = self.base.logs
        page, form, _ = self._page(
            "Link statistics",
            "Optional. If you keep copies of your server's Apache access logs on this computer, "
            "htlinks counts the clicks on every link. Plain and .gz files both work.")
        self.k_logs = QCheckBox("Count clicks from access logs", checked=bool(lg.dir))
        form.addRow("", self.k_logs)
        self.e_logs = QLineEdit(lg.dir, placeholderText="Folder with access logs")
        form.addRow("Log folder", self._with_browse(self.e_logs, "Log folder"))
        self.e_pattern = QLineEdit(lg.pattern or self.base.log_pattern)
        self._pattern_auto = not lg.pattern
        self.e_pattern.textEdited.connect(lambda _: setattr(self, "_pattern_auto", False))
        form.addRow("File pattern", self.e_pattern)
        self._hint(form, "Which files in the folder belong to this site; * matches anything. "
                         "Separate several patterns with commas, e.g. one per domain.")
        self.k_bots = QCheckBox("Leave out bots and link-preview fetchers", checked=lg.exclude_bots)
        form.addRow("", self.k_bots)
        self.log_banner = QLabel(objectName="banner", wordWrap=True)
        form.addRow("", self.log_banner)
        for w in (self.e_logs, self.e_pattern):
            w.textChanged.connect(self._count_logs)
        self.k_logs.toggled.connect(self._count_logs)
        self._count_logs()
        return page

    def _page_start(self):
        pg = self.base.page
        page, form, _ = self._page(
            "Start page",
            "Optional. A small page for people who open the bare address of your short-link site. "
            "It can point to your website, offer a contact link and list the short links you pick. "
            "htlinks publishes it together with your links.")
        self.k_page = QCheckBox(f"Publish a start page ({pg.file})", checked=pg.enabled)
        form.addRow("", self.k_page)
        self.e_ptitle = QLineEdit(pg.title)
        form.addRow("Heading", self.e_ptitle)
        self.e_pintro = QLineEdit(pg.intro, placeholderText="Optional: a sentence about this site")
        form.addRow("Introduction", self.e_pintro)
        self.e_phome = QLineEdit(pg.home_url, placeholderText="https://…  your website")
        self.e_phome_label = QLineEdit(pg.home_label, placeholderText="Link text")
        self.e_phome_label.setMaximumWidth(180)
        hw = QWidget()
        h = QHBoxLayout(hw)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.e_phome, 1)
        h.addWidget(self.e_phome_label)
        form.addRow("Website", hw)
        self.e_pcontact = QLineEdit(pg.contact, placeholderText="Email address or URL")
        form.addRow("Contact", self.e_pcontact)
        self.k_psource = QCheckBox("Link to the htlinks source code", checked=pg.source_link)
        form.addRow("", self.k_psource)
        self.k_pauto_og = QCheckBox("Automatically fetch preview image (og:image) when listing a link",
                                    checked=pg.auto_og_image)
        form.addRow("", self.k_pauto_og)
        self._hint(form, "To list a link on the page, edit it and tick “Show on the start page”. "
                         "Everything on this page is public.")
        row = QHBoxLayout()
        self.preview_btn = button("Preview in browser", slot=self.preview_page)
        row.addWidget(self.preview_btn)
        row.addStretch()
        form.addRow("", row)
        self.k_page.toggled.connect(self._page_toggled)
        self._page_toggled()
        return page

    def _page_toggled(self, *_):
        on = self.k_page.isChecked()
        for w in (self.e_ptitle, self.e_pintro, self.e_phome, self.e_phome_label, self.e_pcontact,
                  self.k_psource, self.k_pauto_og, self.preview_btn):
            w.setEnabled(on)
        self.e_ptitle.setPlaceholderText(self.collect().host or "Your site's address")

    def preview_page(self):
        msg = self.problem(3)
        if msg:
            QMessageBox.warning(self, "htlinks", msg)
            return
        cfg = self.collect()
        doc = getattr(self.parent(), "doc", None)
        html = page_mod.render(cfg, doc.links if doc else [])
        tmp_dir = Path(tempfile.mkdtemp(prefix="htlinks-"))
        previews_dir = cfg.work_path / "previews"
        if cfg.work_dir and previews_dir.is_dir():
            shutil.copytree(previews_dir, tmp_dir / "previews", dirs_exist_ok=True)
            html = html.replace('src="/previews/', 'src="previews/')
        path = tmp_dir / "index.html"
        path.write_text(html, encoding="utf-8")
        webbrowser.open(path.as_uri())

    def _page_finish(self):
        page, form, lay = self._page("Ready to go", "")
        self.summary = label("", wrap=True)
        self.summary.setTextFormat(Qt.RichText)
        lay.insertWidget(2, self.summary)
        return page

    # -- behaviour -----------------------------------------------------------
    def _base_changed(self, *_):
        cfg = self.collect()
        others = cfg.short_urls("name")[1:]
        self.base_preview.setText(
            (f"Short links will look like {cfg.short_url('name')}"
             + (f", and work at {', '.join(others)} too" if others else "")) if cfg.host else "")
        if not cfg.host:
            return
        if self.first_run and not self.e_work.isModified():
            self.e_work.setText(str(Path.home() / "htlinks" / cfg.host))
        if self._pattern_auto:
            self.e_pattern.setText(_auto_patterns(cfg))
        self.e_ptitle.setPlaceholderText(cfg.host)

    def _count_logs(self, *_):
        on = self.k_logs.isChecked()
        for w in (self.e_logs, self.e_pattern, self.k_bots):
            w.setEnabled(on)
        folder = self.e_logs.text().strip()
        if not on or not folder:
            self.log_banner.hide()
            return
        if not Path(folder).expanduser().is_dir():
            repolish(self.log_banner, kind="error")
            self.log_banner.setText("That folder does not exist.")
        else:
            patterns = config_mod.split_patterns(self.e_pattern.text()) or ["*"]
            n = len(logstats.log_files(folder, patterns))
            repolish(self.log_banner, kind="ok" if n else "warn")
            self.log_banner.setText(f"{n} matching log file{'s' if n != 1 else ''} found." if n else
                                    "No files match this pattern yet.")
        self.log_banner.show()

    def collect(self) -> Config:
        cfg = copy.deepcopy(self.base)
        cfg.base_url = self.e_base.text().strip()
        scheme = "http" if cfg.base_url.startswith("http://") else "https"
        cfg.aliases = [a for a in (config_mod.normalize_base_url(x, scheme)
                                   for x in config_mod.parse_aliases(self.e_alias.text())) if a]
        cfg.work_dir = self.e_work.text().strip()
        cfg.default_code = self.c_code.currentData()
        cfg.appearance = self.c_look.currentData()
        cfg.review_before_publish = self.k_review.isChecked()
        f = cfg.ftp
        f.host, f.user = self.e_host.text().strip(), self.e_user.text().strip()
        f.port = int(self.s_port.text() or 21)
        f.password_store = self.c_store.currentData()
        f.tls = self.c_tls.currentData()
        f.verify_tls, f.passive = self.k_verify.isChecked(), self.k_passive.isChecked()
        f.remote_dir = self.e_rdir.text().strip() or "/"
        f.remote_file = self.e_rfile.text().strip() or ".htaccess"
        if self.k_logs.isChecked() and self.e_logs.text().strip():
            cfg.logs.dir = self.e_logs.text().strip()
            pattern = self.e_pattern.text().strip()
            cfg.logs.pattern = "" if pattern == _auto_patterns(cfg) else pattern
        else:
            cfg.logs.dir = ""
        cfg.logs.exclude_bots = self.k_bots.isChecked()
        pg = cfg.page
        pg.enabled = self.k_page.isChecked()
        pg.title, pg.intro = self.e_ptitle.text().strip(), self.e_pintro.text().strip()
        pg.home_url, pg.home_label = self.e_phome.text().strip(), self.e_phome_label.text().strip()
        pg.contact = self.e_pcontact.text().strip()
        pg.source_link = self.k_psource.isChecked()
        pg.auto_og_image = self.k_pauto_og.isChecked()
        return cfg

    def test_connection(self):
        cfg, password = self.collect(), self.e_pass.text()
        repolish(self.banner, kind="info")
        self.banner.setText("Connecting…")
        self.banner.show()

        def done(info):
            found = (f"{cfg.ftp.remote_file} found in {info['cwd']}." if info["exists"] else
                     f"No {cfg.ftp.remote_file} in {info['cwd']} yet; htlinks will create one.")
            if info["secure"]:
                repolish(self.banner, kind="ok")
                self.banner.setText(f"Connected securely. {found}")
            else:
                repolish(self.banner, kind="warn")
                self.banner.setText(f"Connected, but without encryption. {found}")

        def failed(exc):
            repolish(self.banner, kind="error")
            msg = str(exc)
            if "CERTIFICATE_VERIFY_FAILED" in msg:
                msg += ("\nThe server's certificate could not be verified. If you trust this host, "
                        "untick “Verify certificate” and test again.")
            self.banner.setText(msg)

        self.tasks.run(lambda: ftp_mod.probe(cfg.ftp, password), done, "Connecting", failed)

    def problem(self, i: int | None = None) -> str | None:
        cfg = self.collect()
        i = self.stack.currentIndex() if i is None else i
        if i == 0:
            if not cfg.base_url.startswith(("http://", "https://")) or not cfg.host:
                return "Enter the full base URL, starting with https://"
            if not cfg.work_dir:
                return "Choose a working folder."
            if len(cfg.aliases) > config_mod.MAX_ALIASES:
                return f"At most {config_mod.MAX_ALIASES} other domains."
        if i == 1 and not (cfg.ftp.host and cfg.ftp.user):
            return "Host and user are needed."
        if i == 2 and self.k_logs.isChecked() and not Path(self.e_logs.text().strip()).expanduser().is_dir():
            return "The log folder does not exist."
        if i == 3 and cfg.page.enabled:
            if cfg.page.home_url and not page_mod.home_href(cfg.page.home_url):
                return "The website for the start page must be a full URL, starting with https://"
            if cfg.page.contact and not page_mod.contact_href(cfg.page.contact):
                return "The contact for the start page must be an email address or a full URL."
        return None

    def show_page(self, i):
        self.stack.setCurrentIndex(i)
        for n, lab in enumerate(self.step_labels):
            repolish(lab, state="current" if n == i else "done" if n < i else "")
        last = i == self.stack.count() - 1
        if self.first_run:
            self.back_btn.setVisible(i > 0)
            self.next_btn.setText("Connect and finish" if last else "Continue")
        else:
            # Settings: pages are tabs, and Save works from any of them.
            self.back_btn.hide()
            self.next_btn.setText("Save")
        if self.first_run and last:
            cfg = self.collect()
            self.summary.setText(
                f"<p>Short links will look like <b>{cfg.short_url('name')}</b>.</p>"
                f"<p>htlinks now connects to <b>{cfg.ftp.host}</b> and looks for {cfg.ftp.remote_file} in "
                f"<b>{cfg.ftp.remote_dir}</b>. If it exists, it is downloaded and kept as it is. "
                f"If not, htlinks creates a small working one for you to publish.</p>"
                f"<p>Working copy: {Path(cfg.work_dir).expanduser() / cfg.local_file}<br>"
                f"Statistics: {'from ' + cfg.logs.dir if cfg.logs.dir else 'off'}<br>"
                f"Start page: {'on' if cfg.page.enabled else 'off'}</p>")

    def _check(self, pages) -> bool:
        """Validate pages in order; on the first problem, show that page and say why."""
        for i in pages:
            msg = self.problem(i)
            if msg:
                self.show_page(i)
                QMessageBox.warning(self, "htlinks", msg)
                return False
        return True

    def goto(self, i: int):
        current = self.stack.currentIndex()
        if i == current:
            return
        # During first-time setup you can go back freely, but not skip past a
        # page that is still incomplete. In Settings every page is reachable.
        if self.first_run and i > current and not self._check(range(current, i)):
            return
        self.show_page(i)

    def next(self):
        current = self.stack.currentIndex()
        if self.first_run and current < self.stack.count() - 1:
            if self._check([current]):
                self.show_page(current + 1)
            return
        if not self._check(range(self.stack.count())):
            return
        cfg = self.collect()
        try:
            config_mod.set_password(cfg, self.e_pass.text())
        except Exception as exc:
            show_error(self, exc)
            return
        self.result_config = cfg
        self.accept()

    def back(self):
        self.show_page(max(0, self.stack.currentIndex() - 1))


# -----------------------------------------------------------------------------
# Link editor
# -----------------------------------------------------------------------------

class LinkDialog(QDialog):
    def __init__(self, parent, cfg: Config, taken: set[str], link: Link | None, apply):
        super().__init__(parent)
        self.cfg, self.taken, self.apply = cfg, taken, apply
        editing = link is not None
        self.setWindowTitle("Edit link" if editing else "New link")
        self.setMinimumWidth(620)
        link = link or Link("", "", cfg.default_code)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(6)
        lay.addWidget(label("Edit link" if editing else "New short link", "title"))
        lay.addSpacing(12)
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.e_target = QLineEdit(link.target, placeholderText="https://…  the page this link points to")
        form.addRow("Destination", self.e_target)
        sl = QWidget()
        h = QHBoxLayout(sl)
        h.setContentsMargins(0, 0, 0, 0)
        self.e_slug = QLineEdit(link.slug, placeholderText="leave empty for a random name")
        h.addWidget(self.e_slug, 1)
        h.addWidget(button("Random", slot=lambda: self.e_slug.setText(random_slug(self.taken))))
        form.addRow("Short name", sl)
        self.preview = label("", "muted", selectable=True)
        form.addRow("", self.preview)
        self.c_code = QComboBox()
        for code in CODES:
            self.c_code.addItem(f"{code} – {CODE_HELP[code]}", code)
        self.c_code.setCurrentIndex(CODES.index(link.code))
        form.addRow("Redirect", self.c_code)
        self.k_query = QCheckBox("Pass the visitor's ?query string on to the destination",
                                 checked=link.forward_query)
        form.addRow("", self.k_query)
        self.e_note = QLineEdit(link.note, placeholderText="Optional, only for you")
        form.addRow("Note", self.e_note)
        self.k_listed = QCheckBox("Show this link on the start page", checked=link.listed)
        form.addRow("Start page", self.k_listed)
        self.e_comment = QLineEdit(link.comment, placeholderText="Public: what visitors find behind this link")
        self.e_comment.setEnabled(link.listed)
        form.addRow("Comment", self.e_comment)
        img_row = QWidget()
        ih = QHBoxLayout(img_row)
        ih.setContentsMargins(0, 0, 0, 0)
        self.e_image = QLineEdit(link.image, placeholderText="Auto og:image, custom URL, or Screenshot")
        self.e_image.setEnabled(link.listed)
        self.b_fetch_img = button("Fetch OG", slot=self._fetch_og_image)
        self.b_fetch_img.setEnabled(link.listed)
        self.b_shot_img = button("Screenshot", slot=self._capture_screenshot)
        self.b_shot_img.setEnabled(link.listed)
        self.b_clear_img = button("Clear", "ghost", slot=lambda: self.e_image.setText(""))
        self.b_clear_img.setEnabled(link.listed)
        ih.addWidget(self.e_image, 1)
        ih.addWidget(self.b_fetch_img)
        ih.addWidget(self.b_shot_img)
        ih.addWidget(self.b_clear_img)
        form.addRow("Preview image", img_row)
        self.img_status = label("", "faint", wrap=True)
        self.img_status.hide()
        form.addRow("", self.img_status)
        self.k_listed.toggled.connect(self._listed_toggled)
        self.page_hint = label("The start page is switched off. Turn it on in Settings to publish it.",
                               "faint", wrap=True)
        self.page_hint.setVisible(link.listed and not cfg.page.enabled)
        form.addRow("", self.page_hint)
        lay.addLayout(form)
        self.error = QLabel(objectName="banner", wordWrap=True)
        repolish(self.error, kind="error")
        self.error.hide()
        lay.addWidget(self.error)
        lay.addSpacing(10)
        bar = QHBoxLayout()
        bar.addStretch()
        bar.addWidget(button("Cancel", "ghost", self.reject))
        ok = button("Save link", "primary", self.save)
        ok.setDefault(True)
        bar.addWidget(ok)
        lay.addLayout(bar)
        self.e_slug.textChanged.connect(self._preview)
        self._preview()
        self.e_target.setFocus()

    def _listed_toggled(self, on):
        for w in (self.e_comment, self.e_image, self.b_fetch_img, self.b_shot_img, self.b_clear_img):
            w.setEnabled(on)
        self.page_hint.setVisible(on and not self.cfg.page.enabled)
        if on:
            self.e_comment.setFocus()
            if self.cfg.page.auto_og_image and not self.e_image.text().strip() and self.e_target.text().strip():
                self._fetch_og_image(silent=True)

    def _fetch_og_image(self, silent: bool = False):
        target = self.e_target.text().strip()
        if not target:
            if not silent:
                self.img_status.setText("Enter a destination URL first.")
                self.img_status.show()
            return
        self.img_status.setText("Looking up og:image…")
        self.img_status.show()
        self.b_fetch_img.setEnabled(False)

        def run():
            found = preview_mod.fetch_og_image(target)
            def done():
                self.b_fetch_img.setEnabled(self.k_listed.isChecked())
                if found:
                    if not self.e_image.text().strip() or not silent:
                        self.e_image.setText(found)
                    self.img_status.setText("Preview image fetched from page.")
                elif not silent:
                    self.img_status.setText("No og:image found. You can paste a URL or click Screenshot.")
                else:
                    self.img_status.hide()
            QTimer.singleShot(0, self, done)

        threading.Thread(target=run, daemon=True).start()

    def _capture_screenshot(self):
        target = self.e_target.text().strip()
        if not target:
            self.img_status.setText("Enter a destination URL first.")
            self.img_status.show()
            return
        slug = self.e_slug.text().strip().strip("/")
        if not slug:
            slug = random_slug(self.taken)
            self.e_slug.setText(slug)
        fname = preview_mod.safe_preview_filename(slug)
        dest = self.cfg.work_path / "previews" / fname
        self.img_status.setText("Capturing screenshot…")
        self.img_status.show()
        self.b_shot_img.setEnabled(False)

        def run():
            err = ""
            try:
                preview_mod.capture_screenshot(target, dest)
            except Exception as exc:
                err = str(exc)
            def done():
                self.b_shot_img.setEnabled(self.k_listed.isChecked())
                if err:
                    self.img_status.setText(err)
                else:
                    self.e_image.setText(f"/previews/{fname}")
                    self.img_status.setText(f"Saved screenshot to previews/{fname} (uploaded on publish).")
            QTimer.singleShot(0, self, done)

        threading.Thread(target=run, daemon=True).start()

    def _preview(self):
        slug = self.e_slug.text().strip().strip("/")
        self.preview.setText(self.cfg.short_url(slug or "…"))

    def save(self):
        if not self.e_slug.text().strip():
            self.e_slug.setText(random_slug(self.taken))
        link = Link(self.e_slug.text(), self.e_target.text(), self.c_code.currentData(),
                    self.k_query.isChecked(), self.e_note.text(),
                    self.k_listed.isChecked(), self.e_comment.text(), self.e_image.text())
        try:
            self.apply(validate(link))
        except LinkError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.accept()


# -----------------------------------------------------------------------------
# Diff / publish confirmation
# -----------------------------------------------------------------------------

class DiffHighlighter(QSyntaxHighlighter):
    def __init__(self, doc, theme):
        super().__init__(doc)
        self.fmt = {}
        for key, color in (("+", theme["ok"]), ("-", theme["danger"]), ("@", theme["text3"])):
            f = QTextCharFormat()
            f.setForeground(QColor(color))
            self.fmt[key] = f

    def highlightBlock(self, text):
        if text.startswith(("+++", "---")):
            self.setFormat(0, len(text), self.fmt["@"])
        elif text[:1] in self.fmt:
            self.setFormat(0, len(text), self.fmt[text[:1]])


class DiffDialog(QDialog):
    def __init__(self, parent, theme, title, intro, diff, ok_text):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(920, 580)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.addWidget(label(title, "title"))
        lines = diff.splitlines()
        added = sum(1 for l in lines if l.startswith("+") and not l.startswith("+++"))
        removed = sum(1 for l in lines if l.startswith("-") and not l.startswith("---"))
        lay.addWidget(label(f"{intro}  ·  {added} line{'s' if added != 1 else ''} added, "
                            f"{removed} removed", "muted", wrap=True))
        lay.addSpacing(8)
        text = QPlainTextEdit(diff, readOnly=True)
        text.setLineWrapMode(QPlainTextEdit.NoWrap)
        text.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.hl = DiffHighlighter(text.document(), theme)
        lay.addWidget(text, 1)
        lay.addSpacing(8)
        bar = QHBoxLayout()
        bar.addStretch()
        bar.addWidget(button("Cancel", "ghost", self.reject))
        ok = button(ok_text, "primary", self.accept)
        ok.setDefault(True)
        bar.addWidget(ok)
        lay.addLayout(bar)


# -----------------------------------------------------------------------------
# Link table
# -----------------------------------------------------------------------------

COL_SLUG, COL_TARGET, COL_CODE, COL_CLICKS = range(4)
SORT_ROLE = Qt.UserRole + 1
NOTE_ROLE = Qt.UserRole + 2
LISTED_ROLE = Qt.UserRole + 3


class LinkModel(QAbstractTableModel):
    HEADERS = ["SHORT NAME", "DESTINATION", "TYPE", "CLICKS"]

    def __init__(self):
        super().__init__()
        self.links: list[Link] = []
        self.clicks: dict[str, int] | None = None

    def set_links(self, links):
        self.beginResetModel()
        self.links = list(links)
        self.endResetModel()

    def set_clicks(self, clicks):
        self.clicks = clicks
        if self.links:
            self.dataChanged.emit(self.index(0, COL_CLICKS), self.index(len(self.links) - 1, COL_CLICKS))

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.links)

    def columnCount(self, parent=QModelIndex()):
        return 4

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal:
            if role == Qt.DisplayRole:
                return self.HEADERS[section]
            if role == Qt.TextAlignmentRole:
                return int((Qt.AlignRight if section == COL_CLICKS else Qt.AlignLeft) | Qt.AlignVCenter)
        return None

    def data(self, index, role=Qt.DisplayRole):
        link = self.links[index.row()]
        col = index.column()
        if role == Qt.UserRole:
            return link.key
        if role == NOTE_ROLE:
            return link.note
        if role == LISTED_ROLE:
            return link.listed
        if role == Qt.ToolTipRole and col == COL_SLUG and link.listed:
            return "On the start page" + (f": {link.comment}" if link.comment else "")
        clicks = None if self.clicks is None else self.clicks.get(link.key, 0)
        if role == Qt.DisplayRole:
            return [link.slug, link.target, str(link.code), "" if clicks is None else f"{clicks:,}"][col]
        if role == SORT_ROLE:
            return [link.key, link.target.lower(), link.code, -1 if clicks is None else clicks][col]
        if role == Qt.TextAlignmentRole:
            return int((Qt.AlignRight if col == COL_CLICKS else Qt.AlignLeft) | Qt.AlignVCenter)
        if role == Qt.ToolTipRole and col == COL_TARGET:
            return link.target
        return None


class LinkFilter(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.needle = ""
        self.setSortRole(SORT_ROLE)

    def set_needle(self, text):
        self.needle = text.strip().lower()
        self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        if not self.needle:
            return True
        link = self.sourceModel().links[row]
        return any(self.needle in s.lower() for s in (link.slug, link.target, link.note, link.comment))


class LinkDelegate(QStyledItemDelegate):
    """Short name with its note underneath (and a dot if it is on the start page);
    destination as host + muted path; type as a pill."""

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.theme = theme

    def paint(self, painter, option, index):
        col = index.column()
        self.initStyleOption(option, index)
        widget = option.widget
        style = widget.style() if widget else QApplication.style()
        if col == COL_CLICKS:
            option.rect = option.rect.adjusted(0, 0, -14, 0)
            return super().paint(painter, option, index)
        option.text = ""
        style.drawControl(QStyle.CE_ItemViewItem, option, painter, widget)
        r = option.rect.adjusted(14, 0, -10, 0)
        painter.save()
        text_c, muted_c = QColor(self.theme["text"]), QColor(self.theme["text2"])
        font = QFont(option.font)
        small = QFont(option.font)
        small.setPointSizeF(option.font.pointSizeF() * 0.88)
        if col == COL_SLUG:
            note = index.data(NOTE_ROLE)
            font.setWeight(QFont.DemiBold)
            painter.setFont(font)
            painter.setPen(text_c)
            fm = painter.fontMetrics()
            listed = index.data(LISTED_ROLE)
            slug = fm.elidedText(index.data(), Qt.ElideRight, r.width() - (14 if listed else 0))
            h = fm.height()
            top = r.center().y() - h + 1 if note else r.center().y() - h / 2
            if listed:
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(self.theme["accent"]))
                painter.drawEllipse(QPointF(r.x() + fm.horizontalAdvance(slug) + 9, top + h / 2 + 1), 3, 3)
                painter.setPen(text_c)
            if note:
                painter.drawText(QRectF(r.x(), top, r.width(), h), Qt.AlignLeft | Qt.AlignVCenter, slug)
                painter.setFont(small)
                painter.setPen(muted_c)
                note = painter.fontMetrics().elidedText(note, Qt.ElideRight, r.width())
                painter.drawText(QRectF(r.x(), top + h, r.width(), h), Qt.AlignLeft | Qt.AlignVCenter, note)
            else:
                painter.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, slug)
        elif col == COL_TARGET:
            url = index.data()
            host = urlsplit(url).netloc
            rest = url[url.find(host) + len(host):] if host else url
            painter.setFont(font)
            fm = painter.fontMetrics()
            host_w = min(fm.horizontalAdvance(host), r.width())
            painter.setPen(text_c)
            painter.drawText(QRectF(r.x(), r.y(), host_w, r.height()), Qt.AlignLeft | Qt.AlignVCenter,
                             fm.elidedText(host, Qt.ElideRight, r.width()))
            rest_w = r.width() - host_w
            if rest_w > 10:
                painter.setPen(muted_c)
                painter.drawText(QRectF(r.x() + host_w, r.y(), rest_w, r.height()),
                                 Qt.AlignLeft | Qt.AlignVCenter, fm.elidedText(rest, Qt.ElideRight, rest_w))
        else:
            code = index.data()
            permanent = code in ("301", "308")
            painter.setRenderHint(QPainter.Antialiasing)
            small.setWeight(QFont.DemiBold)
            painter.setFont(small)
            fm = painter.fontMetrics()
            w, h = fm.horizontalAdvance(code) + 16, fm.height() + 4
            pill = QRectF(r.x(), r.center().y() - h / 2 + 1, w, h)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self.theme["warn_soft" if permanent else "surface2"]))
            painter.drawRoundedRect(pill, h / 2, h / 2)
            painter.setPen(QColor(self.theme["warn" if permanent else "text2"]))
            painter.drawText(pill, Qt.AlignCenter, code)
        painter.restore()


# -----------------------------------------------------------------------------
# Detail panel with chart
# -----------------------------------------------------------------------------

class DailyChart(QWidget):
    """Clicks per day as thin bars with rounded tops and a hover readout."""

    def __init__(self, theme):
        super().__init__()
        self.theme = theme
        self.days: list = []
        self.hover: int | None = None
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(170)

    def set_days(self, days):
        self.days, self.hover = days, None
        self.update()

    def _plot(self):
        left, right, top, bottom = 38, 6, 24, 20
        return QRectF(left, top, self.width() - left - right, self.height() - top - bottom)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = self.theme
        small = QFont(self.font())
        small.setPointSizeF(self.font().pointSizeF() * 0.82)
        p.setFont(small)
        plot = self._plot()
        if not self.days or not any(n for _, n in self.days):
            p.setPen(QColor(t["text3"]))
            p.drawText(self.rect(), Qt.AlignCenter, "No clicks in this period")
            return
        peak = max(n for _, n in self.days)
        step = nice_step(peak)
        top_val = -(-peak // step) * step
        for v in range(0, top_val + 1, step):
            y = plot.bottom() - plot.height() * v / top_val
            p.setPen(QColor(t["grid"]))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(t["text3"]))
            p.drawText(QRectF(0, y - 8, plot.left() - 6, 16), Qt.AlignRight | Qt.AlignVCenter, f"{v:,}")
        n = len(self.days)
        slot = plot.width() / n
        gap = 2 if slot > 5 else 0
        bar_w = max(1.0, slot - gap)
        p.setPen(Qt.NoPen)
        for i, (_, count) in enumerate(self.days):
            if not count:
                continue
            h = max(2.0, plot.height() * count / top_val)
            x = plot.left() + i * slot + (slot - bar_w) / 2
            rect = QRectF(x, plot.bottom() - h, bar_w, h)
            p.setBrush(QColor(t["accent_hover"] if i == self.hover else t["accent"]))
            radius = min(4.0, bar_w / 2, h)
            path = QPainterPath()
            path.moveTo(rect.bottomLeft())
            path.lineTo(rect.left(), rect.top() + radius)
            path.quadTo(rect.topLeft(), QPointF(rect.left() + radius, rect.top()))
            path.lineTo(rect.right() - radius, rect.top())
            path.quadTo(rect.topRight(), QPointF(rect.right(), rect.top() + radius))
            path.lineTo(rect.bottomRight())
            path.closeSubpath()
            p.drawPath(path)
        p.setPen(QColor(t["text3"]))
        p.drawText(QRectF(plot.left(), plot.bottom() + 4, 100, 16), Qt.AlignLeft | Qt.AlignTop,
                   f"{self.days[0][0]:%d %b}")
        p.drawText(QRectF(plot.right() - 100, plot.bottom() + 4, 100, 16), Qt.AlignRight | Qt.AlignTop,
                   f"{self.days[-1][0]:%d %b}")
        if self.hover is not None:
            day, count = self.days[self.hover]
            bold = QFont(small)
            bold.setWeight(QFont.DemiBold)
            p.setFont(bold)
            p.setPen(QColor(t["text"]))
            p.drawText(QRectF(plot.left(), 0, plot.width(), 18), Qt.AlignRight | Qt.AlignVCenter,
                       f"{day:%a %d %b}:  {count:,} click{'s' if count != 1 else ''}")

    def mouseMoveEvent(self, e):
        plot = self._plot()
        x = e.position().x()
        if self.days and plot.left() <= x <= plot.right():
            i = int((x - plot.left()) / (plot.width() / len(self.days)))
            self.hover = min(len(self.days) - 1, max(0, i))
        else:
            self.hover = None
        self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()


def nice_step(peak: int) -> int:
    raw = max(1, peak) / 4
    for m in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000):
        if raw <= m:
            return m
    return int(raw)


class DetailPanel(QFrame):
    edit = Signal()
    delete = Signal()
    copy = Signal()

    def __init__(self, theme):
        super().__init__(objectName="card")
        self.theme = theme
        self.setMinimumWidth(340)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget(objectName="scrollbody")
        scroll.setWidget(body)
        outer.addWidget(scroll)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(22, 20, 22, 20)
        lay.setSpacing(8)

        self.empty = label("Select a link to see its details.", "muted", wrap=True)
        lay.addWidget(self.empty)

        self.content = QWidget()
        c = QVBoxLayout(self.content)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(6)
        self.slug = label("", "title", selectable=True)
        c.addWidget(self.slug)
        row = QHBoxLayout()
        self.short = label("", "muted", selectable=True)
        row.addWidget(self.short, 1)
        row.addWidget(button("Copy", slot=self.copy.emit, tip="Copy the short URL"))
        c.addLayout(row)
        c.addSpacing(10)
        c.addWidget(label("GOES TO", "caps"))
        self.target = label("", wrap=True)
        self.target.setTextFormat(Qt.RichText)
        self.target.setOpenExternalLinks(True)
        c.addWidget(self.target)
        self.meta = label("", "muted", wrap=True)
        c.addWidget(self.meta)
        self.note = label("", wrap=True)
        c.addWidget(self.note)
        self.page_box = QWidget()
        pb = QVBoxLayout(self.page_box)
        pb.setContentsMargins(0, 10, 0, 0)
        pb.setSpacing(6)
        self.page_cap = label("", "caps")
        pb.addWidget(self.page_cap)
        self.page_text = label("", wrap=True, selectable=True)
        pb.addWidget(self.page_text)
        c.addWidget(self.page_box)
        c.addSpacing(8)
        c.addWidget(divider())
        c.addSpacing(8)

        self.stats_box = QWidget()
        s = QVBoxLayout(self.stats_box)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(6)
        self.period_label = label("", "caps")
        s.addWidget(self.period_label)
        nums = QGridLayout()
        nums.setHorizontalSpacing(28)
        nums.setVerticalSpacing(0)
        self.n_clicks, self.n_visitors, self.n_bots = label("", "big"), label("", "big"), label("", "big")
        for i, (w, cap) in enumerate(((self.n_clicks, "clicks"), (self.n_visitors, "visitors (est.)"),
                                      (self.n_bots, "bot hits"))):
            nums.addWidget(w, 0, i)
            nums.addWidget(label(cap, "muted"), 1, i)
        nums.setColumnStretch(3, 1)
        s.addLayout(nums)
        s.addSpacing(10)
        self.chart = DailyChart(theme)
        s.addWidget(self.chart)
        s.addSpacing(10)
        s.addWidget(label("TOP SOURCES", "caps"))
        self.sources = QGridLayout()
        self.sources.setColumnStretch(0, 1)
        self.sources.setVerticalSpacing(4)
        s.addLayout(self.sources)
        s.addSpacing(4)
        self.last = label("", "faint")
        s.addWidget(self.last)
        c.addWidget(self.stats_box)
        self.no_stats = label("Point htlinks at a folder of access logs in Settings to see clicks here.",
                              "muted", wrap=True)
        c.addWidget(self.no_stats)
        c.addSpacing(14)
        actions = QHBoxLayout()
        actions.addWidget(button("Edit", slot=self.edit.emit))
        self.open_btn = button("Open", "ghost", tip="Open the destination in your browser")
        actions.addWidget(self.open_btn)
        actions.addStretch()
        actions.addWidget(button("Delete", "danger", self.delete.emit))
        c.addLayout(actions)
        lay.addWidget(self.content)
        lay.addStretch()
        self.content.hide()
        self.current: Link | None = None
        self.open_btn.clicked.connect(lambda: self.current and webbrowser.open(self.current.target))

    def show_link(self, cfg: Config, link: Link | None, stats, period_text: str, has_logs: bool, loading: bool,
                  host: str | None = None):
        self.current = link
        self.empty.setVisible(link is None)
        self.content.setVisible(link is not None)
        if link is None:
            return
        self.slug.setText(link.slug)
        self.short.setText(cfg.short_url(link.slug, host))
        t = link.target
        self.target.setText(f'<a href="{t}" style="color:{self.theme["accent"]}; text-decoration:none">'
                            f'{breakable(t).replace("&", "&amp;")}</a>')
        kind = "permanent" if link.code in (301, 308) else "temporary"
        self.meta.setText(f"{link.code} {kind} redirect  ·  "
                          f"{'passes the ?query on' if link.forward_query else 'drops the ?query'}")
        self.note.setText(link.note)
        self.note.setVisible(bool(link.note))
        self.page_box.setVisible(link.listed)
        self.page_cap.setText("ON THE START PAGE" if cfg.page.enabled else "ON THE START PAGE  ·  SWITCHED OFF")
        self.page_text.setText(link.comment or "Listed without a comment.")
        repolish(self.page_text, role="" if link.comment else "muted")
        self.stats_box.setVisible(has_logs)
        self.no_stats.setVisible(not has_logs)
        if not has_logs:
            return
        self.period_label.setText(period_text.upper() + ("  ·  LOADING…" if loading else ""))
        while self.sources.count():
            w = self.sources.takeAt(0).widget()
            if w:
                w.deleteLater()
        if stats is None:
            for w in (self.n_clicks, self.n_visitors, self.n_bots):
                w.setText("–")
            self.chart.set_days([])
            self.last.setText("")
            return
        st, series = stats
        self.n_clicks.setText(f"{st.clicks:,}")
        self.n_visitors.setText(f"{st.unique:,}")
        self.n_bots.setText(f"{st.bots:,}")
        self.chart.set_days(series)
        for i, (ref, n) in enumerate(st.referrers.most_common(6)):
            self.sources.addWidget(label(ref), i, 0)
            self.sources.addWidget(label(f"{n:,}", "muted"), i, 1, Qt.AlignRight)
        if not st.referrers:
            self.sources.addWidget(label("No clicks yet", "faint"), 0, 0)
        self.last.setText(f"Last click {st.last:%d %b %Y, %H:%M}" if st.last else "")


# -----------------------------------------------------------------------------
# Main window
# -----------------------------------------------------------------------------

PERIODS = [("7 days", 7), ("30 days", 30), ("90 days", 90), ("1 year", 365), ("All", 0)]


class MainWindow(QMainWindow):
    def __init__(self, cfg: Config, config_path: Path | None, theme: dict):
        super().__init__()
        self.cfg, self.config_path, self.theme = cfg, config_path, theme
        self.ws = Workspace(cfg)
        self.doc = None
        self.report = None
        self.period = 30
        self.report_period = None
        self.tasks = Tasks(self)
        self.resize(1200, 720)
        self.setMinimumSize(860, 520)
        self._build()
        self.toast = Toast(self.centralWidget())
        self.tasks.busy_changed.connect(self._busy)

    # -- layout --------------------------------------------------------------
    def _build(self):
        page = QWidget(objectName="page")
        self.setCentralWidget(page)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(16)

        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        self.title = label("", "title")
        self.subtitle = label("", "muted")
        titles.addWidget(self.title)
        titles.addWidget(self.subtitle)
        head.addLayout(titles)
        head.addStretch()
        self.pill = QLabel(objectName="pill")
        head.addWidget(self.pill, 0, Qt.AlignVCenter)
        head.addSpacing(8)
        self.fetch_btn = button("Reload from server", "ghost", self.pull,
                                "Replace your working copy with the file on the server (F5)")
        self.settings_btn = button("Settings", "ghost", self.open_settings)
        self.publish_btn = button("Publish", "primary", self.publish, "Upload your changes (Ctrl+S)")
        for b in (self.fetch_btn, self.settings_btn, self.publish_btn):
            head.addWidget(b, 0, Qt.AlignVCenter)
        lay.addLayout(head)

        tools = QHBoxLayout()
        self.search = QLineEdit(placeholderText="Search links")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(340)
        tools.addWidget(self.search)
        tools.addStretch()
        # Which domain the short URLs are copied and opened on (sites with aliases).
        self.host_seg = QFrame(objectName="segments")
        self.host_seg.setToolTip("The domain short URLs are copied and opened on")
        self.host_lay = QHBoxLayout(self.host_seg)
        self.host_lay.setContentsMargins(3, 3, 3, 3)
        self.host_lay.setSpacing(2)
        self.host_group = QButtonGroup(self)
        self.host_group.idClicked.connect(self._host_changed)
        tools.addWidget(self.host_seg)
        tools.addSpacing(8)
        self.seg = QFrame(objectName="segments")
        sg = QHBoxLayout(self.seg)
        sg.setContentsMargins(3, 3, 3, 3)
        sg.setSpacing(2)
        self.seg_group = QButtonGroup(self)
        for text, days in PERIODS:
            b = button(text, "seg")
            b.setCheckable(True)
            b.setChecked(days == self.period)
            self.seg_group.addButton(b, days)
            sg.addWidget(b)
        self.seg_group.idClicked.connect(self._period_changed)
        tools.addWidget(self.seg)
        tools.addSpacing(8)
        self.new_btn = button("New link", "primary", self.add_link, "Ctrl+N")
        tools.addWidget(self.new_btn)
        lay.addLayout(tools)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        self.model = LinkModel()
        self.proxy = LinkFilter()
        self.proxy.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setItemDelegate(LinkDelegate(self.theme, self.table))
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setShowGrid(False)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(COL_SLUG, Qt.AscendingOrder)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(50)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setMouseTracking(True)
        hh = self.table.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setSectionResizeMode(COL_SLUG, QHeaderView.Interactive)
        hh.setSectionResizeMode(COL_TARGET, QHeaderView.Stretch)
        hh.setSectionResizeMode(COL_CODE, QHeaderView.Fixed)
        hh.setSectionResizeMode(COL_CLICKS, QHeaderView.Fixed)
        self.table.setColumnWidth(COL_SLUG, 200)
        self.table.setColumnWidth(COL_CODE, 76)
        self.table.setColumnWidth(COL_CLICKS, 96)
        self.table.doubleClicked.connect(lambda _: self.edit_link())
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._show_detail())
        self.search.textChanged.connect(self.proxy.set_needle)

        self.list_stack = QStackedWidget()
        self.list_stack.addWidget(self.table)
        empty = QFrame(objectName="card")
        el = QVBoxLayout(empty)
        el.addStretch()
        el.addWidget(label("No short links yet", "h2"), 0, Qt.AlignHCenter)
        el.addWidget(label("Create your first one. It goes live when you publish.", "muted"), 0, Qt.AlignHCenter)
        el.addSpacing(10)
        el.addWidget(button("New link", "primary", self.add_link), 0, Qt.AlignHCenter)
        el.addStretch()
        self.list_stack.addWidget(empty)
        split.addWidget(self.list_stack)

        self.detail = DetailPanel(self.theme)
        self.detail.edit.connect(self.edit_link)
        self.detail.delete.connect(self.delete_link)
        self.detail.copy.connect(self.copy_url)
        split.addWidget(self.detail)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([760, 400])
        lay.addWidget(split, 1)

        for keys, slot in ((QKeySequence.New, self.add_link), (QKeySequence.Save, self.publish),
                           (QKeySequence.Find, self.search.setFocus), (QKeySequence.Delete, self.delete_link),
                           (QKeySequence.Copy, self.copy_url), (QKeySequence.Refresh, self.pull)):
            act = QAction(self)
            act.setShortcut(keys)
            act.triggered.connect(slot)
            self.addAction(act)
        self._apply_cfg()

    def _apply_cfg(self):
        self._build_host_picker()
        self.title.setText(" + ".join(self.cfg.hosts) or self.cfg.host)
        self.seg.setVisible(bool(self.cfg.logs.dir))
        self.table.setColumnHidden(COL_CLICKS, not self.cfg.logs.dir)
        self.setWindowTitle(f"htlinks – {' + '.join(self.cfg.hosts) or self.cfg.host}")

    def _build_host_picker(self):
        hosts = self.cfg.hosts
        if getattr(self, "copy_host", None) not in hosts:
            self.copy_host = hosts[0] if hosts else None
        for b in self.host_group.buttons():
            self.host_group.removeButton(b)
            self.host_lay.removeWidget(b)
            b.deleteLater()
        for i, host in enumerate(hosts):
            b = button(host, "seg", tip=f"Copy and open short URLs on {host}")
            # The checked button turns bold; size every button for that, so the
            # text isn't clipped when it is picked.
            bold = QFont(b.font())
            bold.setWeight(QFont.DemiBold)
            b.setMinimumWidth(QFontMetrics(bold).horizontalAdvance(host) + 24)
            b.setCheckable(True)
            b.setChecked(host == self.copy_host)
            self.host_group.addButton(b, i)
            self.host_lay.addWidget(b)
        self.host_seg.setVisible(len(hosts) > 1)

    def _host_changed(self, i: int):
        hosts = self.cfg.hosts
        if 0 <= i < len(hosts):
            self.copy_host = hosts[i]
            self._show_detail()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.toast.isVisible():
            self.toast.show_message(self.toast.text())

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.table.hasFocus():
            self.edit_link()
            return
        super().keyPressEvent(e)

    # -- state ---------------------------------------------------------------
    def _busy(self, text):
        if text:
            self.pill.show()
            repolish(self.pill, state="busy")
            self.pill.setText(f"{text}…")
        else:
            self._update_state()

    def _update_state(self):
        ready = self.doc is not None
        for w in (self.fetch_btn, self.new_btn, self.search):
            w.setEnabled(ready)
        if self.tasks.running:
            return
        if not ready:
            self.pill.hide()
            self.publish_btn.setEnabled(False)
            self.subtitle.setText(self.cfg.base_url)
            return
        self.pill.show()
        dirty = self.ws.has_local_changes()
        repolish(self.pill, state="dirty" if dirty else "clean")
        self.pill.setText("Unpublished changes" if dirty else "Published")
        self.publish_btn.setEnabled(dirty)
        n = len(self.doc.links)
        sync = self.ws.last_sync()
        self.subtitle.setText(f"{self.cfg.base_url}  ·  {n} link{'s' if n != 1 else ''}"
                              + (f"  ·  last synced {sync.replace('T', ' ')[:16]}" if sync else ""))

    def start(self):
        if self.ws.exists():
            self.load()
        else:
            self._update_state()
            self.initialize()

    def initialize(self):
        def done(result):
            self.load()
            name = self.cfg.ftp.remote_file
            if result.action == "downloaded":
                msg = f"Downloaded the existing {name} from the server."
            elif result.action == "local":
                msg = f"The server has no {name}; using the one in your working folder."
            else:
                msg = f"The server has no {name} yet, so htlinks created a small working one."
            if result.adoptable:
                n = len(result.adoptable)
                names = ", ".join(l.slug for l in result.adoptable[:12]) + (" …" if n > 12 else "")
                if ask(self, f"Found {n} existing redirect{'s' if n != 1 else ''}",
                       f"{msg}\n\nhtlinks can manage these for you: {names}\n\nThey stay at the "
                       "same place in the file; nothing else changes.", "Manage them", "Not now"):
                    self.ws.adopt()
                    self.load()
                    self.publish()
            elif result.action != "downloaded":
                if ask(self, "Publish the new file?", f"{msg}\n\nUpload it to the server now?", "Publish", "Later"):
                    self.publish()
            else:
                self.toast.show_message(msg, 3000)

        def failed(exc):
            show_error(self, Exception(f"Could not reach the server.\n\n{exc}\n\nCheck Settings, then "
                                       "use Reload from server once the connection works."))
            self._update_state()

        self.tasks.run(self.ws.initialize, done, "Connecting", failed)

    def load(self):
        keep = self._selected_keys()
        try:
            self.doc = self.ws.load()
        except Exception as exc:
            self.doc = None
            show_error(self, exc)
        self.model.set_links(self.doc.links if self.doc else [])
        self.list_stack.setCurrentIndex(0 if self.doc and self.doc.links else 1)
        self._select(keep[0] if keep else None)
        self._update_state()
        self._load_stats()

    def _load_stats(self):
        if not (self.cfg.logs.dir and self.doc):
            self.report = None
            self.model.set_clicks(None)
            self._show_detail()
            return
        cfg, slugs, period = self.cfg, [l.slug for l in self.doc.links], self.period

        def work():
            files = logstats.log_files(cfg.logs.dir, cfg.log_patterns)
            return logstats.collect(files, slugs, logstats.since_days(period), not cfg.logs.exclude_bots)

        def done(report):
            if period != self.period:
                return
            self.report, self.report_period = report, period
            self.model.set_clicks({s.slug.lower(): s.clicks for s in report.stats.values()})
            self._show_detail()

        self.report_period = None
        self._show_detail()
        self.tasks.run(work, done, "Reading logs", lambda exc: self.toast.show_message(f"Logs: {exc}", 4000))

    def _period_changed(self, days):
        self.period = days
        self._load_stats()

    def _selected_keys(self) -> list[str]:
        return [self.proxy.data(i, Qt.UserRole) for i in self.table.selectionModel().selectedRows()]

    def _selected(self) -> Link | None:
        keys = self._selected_keys()
        return self.doc.get(keys[0]) if keys and self.doc else None

    def _select(self, key):
        if key is not None:
            for row in range(self.proxy.rowCount()):
                if self.proxy.data(self.proxy.index(row, 0), Qt.UserRole) == key:
                    self.table.selectRow(row)
                    self.table.scrollTo(self.proxy.index(row, 0))
                    return
        if self.proxy.rowCount():
            self.table.selectRow(0)
        else:
            self._show_detail()

    def _show_detail(self):
        link = self._selected()
        stats = None
        if link and self.report is not None and self.report_period == self.period:
            st = next((s for s in self.report.stats.values() if s.slug.lower() == link.key), None)
            if st is not None:
                stats = (st, self._series(st))
        text = "all time" if self.period == 0 else "last " + next(t for t, d in PERIODS if d == self.period)
        self.detail.show_link(self.cfg, link, stats, text, bool(self.cfg.logs.dir),
                              self.report_period != self.period, host=self.copy_host)

    def _series(self, st):
        end = self.report.end
        if not end:
            return []
        if self.period:
            start = logstats.since_days(self.period).date()
        elif st.by_day:
            start = min(st.by_day)
        else:
            return []
        span = (end.date() - start).days + 1
        return [(start + timedelta(d), st.by_day.get(start + timedelta(d), 0)) for d in range(max(span, 0))]

    def _context_menu(self, pos):
        link = self._selected()
        if not link:
            return
        m = QMenu(self)
        m.addAction("Copy short URL", self.copy_url)
        for host in self.cfg.hosts:
            if host != self.copy_host:
                m.addAction(f"Copy short URL on {host}", lambda h=host: self.copy_url_on(h))
        m.addAction("Open short URL", lambda: webbrowser.open(self.cfg.short_url(link.slug, self.copy_host)))
        m.addAction("Open destination", lambda: webbrowser.open(link.target))
        m.addSeparator()
        m.addAction("Take off the start page" if link.listed else "Show on the start page…", self.toggle_listed)
        m.addAction("Edit…", self.edit_link)
        m.addAction("Delete", self.delete_link)
        m.exec(self.table.viewport().mapToGlobal(pos))

    # -- actions -------------------------------------------------------------
    def _commit(self, change):
        doc = self.ws.load()
        change(doc)
        self.ws.save(doc)

    def add_link(self):
        if self.doc is None:
            return
        taken = {l.key for l in self.doc.links}
        added = []

        def apply(link):
            self._commit(lambda d: d.add(link))
            added.append(link)

        if LinkDialog(self, self.cfg, taken, None, apply).exec():
            self.load()
            self._select(added[0].key)
            self.toast.show_message("Link saved. Publish to make it live.")

    def edit_link(self, preset: Link | None = None):
        """Edit the selected link; preset replaces what the editor starts with."""
        link = self._selected()
        if link is None:
            return
        taken = {l.key for l in self.doc.links if l is not link}
        saved = []

        def apply(new):
            self._commit(lambda d: d.update(link.slug, new))
            saved.append(new)

        start = preset if isinstance(preset, Link) else copy.copy(link)
        if LinkDialog(self, self.cfg, taken, start, apply).exec():
            self.load()
            self._select(saved[0].key)

    def toggle_listed(self):
        link = self._selected()
        if link is None:
            return
        if not link.listed:
            # Listing wants a public comment, so open the editor with the box ticked.
            link = copy.copy(link)
            link.listed = True
            return self.edit_link(link)
        self._commit(lambda d: d.update(link.slug, dataclasses.replace(link, listed=False, comment="")))
        self.load()
        self.toast.show_message(f"{link.slug} is off the start page once you publish.")

    def delete_link(self):
        if self.doc is None or self.search.hasFocus():
            return
        keys = self._selected_keys()
        if not keys:
            return
        names = ", ".join(self.doc.get(k).slug for k in keys)
        if not ask(self, f"Delete {names}?", "The link stops working once you publish.", "Delete", danger=True):
            return

        def change(d):
            for k in keys:
                d.remove(k)

        self._commit(change)
        self.load()

    def copy_url(self, *_):
        # Also a signal slot: Qt may pass a "checked" flag, so no host argument here.
        if self.search.hasFocus():
            self.search.copy()
            return
        self.copy_url_on(self.copy_host)

    def copy_url_on(self, host: str | None):
        link = self._selected()
        if link:
            url = self.cfg.short_url(link.slug, host)
            QGuiApplication.clipboard().setText(url)
            self.toast.show_message(f"Copied {url}")

    def pull(self):
        force = False
        if self.ws.has_local_changes():
            if not ask(self, "Discard unpublished changes?",
                       "Reloading replaces your working copy with the server's version. Your current copy "
                       "is kept in the backups folder.", "Reload anyway", danger=True):
                return
            force = True

        def done(found):
            if not found:
                QMessageBox.information(self, "htlinks", f"There is no {self.cfg.ftp.remote_file} on the server.")
                return
            self.load()
            adoptable = self.doc.adoptable() if self.doc else []
            n = len(adoptable)
            if adoptable and ask(self, f"Manage {n} more redirect{'s' if n != 1 else ''}?",
                                 "The file has redirect rules outside the htlinks section: "
                                 + ", ".join(l.slug for l in adoptable[:8]), "Manage them", "Not now"):
                self.ws.adopt()
                self.load()
            self.toast.show_message("Reloaded the server's version.")

        self.tasks.run(lambda: self.ws.pull(force=force), done, "Reloading")

    def publish(self):
        if not self.ws.exists():
            return

        name = self.cfg.page.file

        def got(found):
            (remote, local), (page_remote, page) = found
            page_same = page is None or page_remote == page
            if remote == local and page_same:
                self.ws.push(remote=remote, page_remote=page_remote)
                self._update_state()
                self.toast.show_message("The server already has this version.")
                return
            if not self.cfg.review_before_publish:
                self._upload(remote, page_remote)
                return
            diff = diff_text(remote, local, "on the server", "after publishing")
            if not page_same:
                diff += diff_text(page_remote, page, f"{name} on the server", f"{name} after publishing")
            if DiffDialog(self, self.theme, "Publish changes", f"Uploading to {self.cfg.ftp.host}",
                          diff or "(new file)", "Publish").exec():
                self._upload(remote, page_remote)

        self.tasks.run(lambda: (self.ws.preview_push(), self.ws.preview_page()), got, "Comparing")

    def _upload(self, remote, page_remote, force=False, replace_page=False):
        def done(_):
            self._update_state()
            self.toast.show_message("Published. Your links are live.")

        def failed(exc):
            if isinstance(exc, PageConflict):
                name = self.cfg.page.file
                if ask(self, f"The server already has a {name}",
                       f"It was not made by htlinks. Replace it with the start page? The server's version "
                       "is saved in the backups folder. Or cancel and switch the start page off in Settings.",
                       "Replace", danger=True):
                    self._upload(remote, page_remote, force, replace_page=True)
            elif isinstance(exc, SyncConflict):
                if ask(self, "The file on the server changed",
                       "Someone or something edited it since your last sync. Overwrite it anyway? "
                       "The server's version is saved in the backups folder. Or cancel and reload it first.",
                       "Overwrite", danger=True):
                    self._upload(remote, page_remote, force=True, replace_page=replace_page)
            else:
                show_error(self, exc)

        self.tasks.run(lambda: self.ws.push(force=force, remote=remote, page_remote=page_remote,
                                            replace_page=replace_page), done, "Uploading", failed)

    def open_settings(self):
        dlg = SetupDialog(self, self.cfg, first_run=False)
        if not dlg.exec():
            return
        new = dlg.result_config
        moved = new.work_path != self.cfg.work_path or new.local_file != self.cfg.local_file
        config_mod.save(new, self.config_path)
        if new.appearance != self.cfg.appearance:
            self.theme.clear()
            self.theme.update(apply_theme(QApplication.instance(), new.appearance))
            self.table.viewport().update()
        self.cfg = new
        self.ws = Workspace(new)
        self._apply_cfg()
        if moved or not self.ws.exists():
            self.initialize()
        else:
            self.load()


# -----------------------------------------------------------------------------
# Entry points
# -----------------------------------------------------------------------------

ICON = Path(__file__).with_name("icon.svg")


def run(config_path: Path | None = None) -> int:
    from .desktop import desktop_file

    entry = desktop_file()
    if entry is not None and entry.exists():
        # Lets the desktop match the window to its launcher and icon.
        QGuiApplication.setDesktopFileName("htlinks")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("htlinks")
    app.setWindowIcon(QIcon(str(ICON)))
    app.setApplicationVersion(__version__)
    pick_font(app)
    cfg = config_mod.load(config_path)
    theme = dict(apply_theme(app, cfg.appearance if cfg else "system"))

    if cfg is None or not cfg.is_complete():
        dlg = SetupDialog(None, cfg, first_run=True)
        if not dlg.exec():
            return 0
        cfg = dlg.result_config
        config_mod.save(cfg, config_path)

    win = MainWindow(cfg, config_path, theme)
    win.show()
    QTimer.singleShot(0, win.start)
    return app.exec()


def main() -> int:
    import argparse

    p = argparse.ArgumentParser(prog="htlinks-gui", description="htlinks desktop app")
    p.add_argument("--config", type=Path, help="settings file to use")
    p.add_argument("--version", action="version", version=f"htlinks {__version__}")
    return run(p.parse_args().config)


if __name__ == "__main__":
    raise SystemExit(main())
