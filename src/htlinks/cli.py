"""Command-line interface. Run `htlinks --help`."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import sys
import tempfile
import webbrowser
from pathlib import Path

from . import __version__
from . import config as config_mod
from . import ftp as ftp_mod
from . import logstats
from . import page as page_mod
from . import preview as preview_mod
from .config import Config
from .htaccess import CODE_HELP, CODES, Link, LinkError, random_slug
from .workspace import PageConflict, SyncConflict, Workspace, diff_text


class CLIError(Exception):
    pass


# -- helpers -------------------------------------------------------------------

def _load_config(args) -> Config:
    cfg = config_mod.load(args.config)
    if cfg is None or not cfg.is_complete():
        raise CLIError("htlinks is not set up yet. Run 'htlinks setup' (or 'htlinks gui').")
    return cfg


def _confirm(question: str, default: bool = False) -> bool:
    if not sys.stdin.isatty():
        return default
    hint = "[Y/n]" if default else "[y/N]"
    answer = input(f"{question} {hint} ").strip().lower()
    return default if not answer else answer in ("y", "yes")


def _ask(label: str, default: str = "", required: bool = False) -> str:
    while True:
        shown = f" [{default}]" if default else ""
        value = input(f"{label}{shown}: ").strip() or default
        if value or not required:
            return value
        print("  This one is required.")


def _table(rows: list[list[str]], headers: list[str]) -> str:
    widths = [max(len(str(x)) for x in col) for col in zip(headers, *rows)]
    fmt = "  ".join(f"{{:<{w}}}" for w in widths)
    out = [fmt.format(*headers), fmt.format(*("-" * w for w in widths))]
    out += [fmt.format(*map(str, r)) for r in rows]
    return "\n".join(line.rstrip() for line in out)


def _conflict(exc: SyncConflict) -> CLIError:
    if isinstance(exc, PageConflict):
        return CLIError(f"{exc}\nUse 'htlinks push --replace-page' to replace it.")
    return CLIError(f"{exc}\nUse 'htlinks push --force' to overwrite.")


def _push(ws: Workspace, force: bool = False) -> None:
    try:
        changed = ws.push(force=force)
    except SyncConflict as exc:
        if not isinstance(exc, PageConflict):
            print(exc.diff, file=sys.stderr)
        raise _conflict(exc) from exc
    print("Published." if changed else "Server already up to date.")


def _preview(ws: Workspace):
    """Fetch the server copies; return them with the diff of everything a push would change."""
    remote, local = ws.preview_push()
    page_remote, page = ws.preview_page()
    name = ws.cfg.page.file
    diff = diff_text(remote, local, "server", "local")
    if page is not None and page_remote != page:
        diff += diff_text(page_remote, page, f"{name} on the server", f"{name} from htlinks")
    changed = remote != local or (page is not None and page_remote != page)
    return remote, page_remote, diff, changed


# -- commands ------------------------------------------------------------------

def cmd_setup(args) -> int:
    path = args.config or config_mod.config_path()
    cfg = config_mod.load(path) or Config()
    print("htlinks setup. Press Enter to keep the value in [brackets].\n")

    print("1/4  Your short-link site")
    while True:
        cfg.base_url = _ask("  Base URL (e.g. https://example.com/)", cfg.base_url, True)
        if cfg.base_url.startswith(("http://", "https://")) and cfg.host:
            break
        print("  Please enter a full URL starting with https://")
    while True:
        aliases = _ask(f"  Other domains serving the same links, up to {config_mod.MAX_ALIASES}, "
                       "separated by commas ('-' for none)", ", ".join(cfg.aliases))
        if aliases.strip() == "-":
            aliases = ""
        cfg.aliases = [a for a in (config_mod.normalize_base_url(x) for x in config_mod.parse_aliases(aliases)) if a]
        if len(cfg.aliases) <= config_mod.MAX_ALIASES:
            break
        print(f"  At most {config_mod.MAX_ALIASES} other domains, please.")
    cfg.work_dir = _ask("  Local working folder", cfg.work_dir or str(Path.home() / "htlinks" / cfg.host), True)

    print("\n2/4  FTP access to the server")
    ftp = cfg.ftp
    ftp.host = _ask("  FTP host", ftp.host or cfg.host, True)
    ftp.port = int(_ask("  Port", str(ftp.port)))
    ftp.user = _ask("  User", ftp.user, True)
    ftp.tls = _ask("  Encryption: require / auto / off", ftp.tls)
    if ftp.tls not in ("require", "auto", "off"):
        ftp.tls = "require"
    ftp.remote_dir = _ask("  Folder on the server that holds .htaccess", ftp.remote_dir)
    stores = ["file", "env"] + (["keyring"] if config_mod.keyring_available() else [])
    ftp.password_store = _ask(f"  Keep the password in: {' / '.join(stores)}",
                              ftp.password_store if ftp.password_store in stores else "file")
    if ftp.password_store not in stores:
        ftp.password_store = "file"
    if ftp.password_store == "env":
        print(f"  The password will be read from ${config_mod.PASSWORD_ENV}.")
        password = os.environ.get(config_mod.PASSWORD_ENV, "")
    else:
        password = getpass.getpass("  Password (Enter keeps the stored one): ") or config_mod.get_password(cfg)
        config_mod.set_password(cfg, password)

    while True:
        print("  Testing the connection ...", end=" ", flush=True)
        try:
            info = ftp_mod.probe(ftp, password)
        except ftp_mod.TransferError as exc:
            print(f"failed\n  {exc}")
            if ftp.verify_tls and "CERTIFICATE_VERIFY_FAILED" in str(exc):
                if _confirm("  The server's certificate cannot be verified (self-signed or shared-host "
                            "certificate). Connect encrypted without verifying it?"):
                    ftp.verify_tls = False
                    continue
            if not _confirm("  Save these settings anyway?"):
                return 1
            break
        print("ok" + (" (encrypted)" if info["secure"] else " (NOT encrypted)"))
        print(f"  {ftp.remote_file} on the server: {'found' if info['exists'] else 'not found'}")
        break

    print("\n3/4  Statistics (optional)")
    cfg.logs.dir = _ask("  Folder with Apache access logs (Enter to skip)", cfg.logs.dir)
    if cfg.logs.dir:
        auto = ", ".join(config_mod.default_log_pattern(h) for h in cfg.hosts)
        answer = _ask("  File name patterns, separated by commas", cfg.log_pattern)
        # Keep the derived default implicit, so it follows later domain changes.
        cfg.logs.pattern = "" if answer == auto else answer
        n = len(logstats.log_files(cfg.logs.dir, cfg.log_patterns))
        print(f"  {n} matching log file(s) found.")

    print("\n4/4  Start page (optional)")
    pg = cfg.page
    pg.enabled = _confirm(f"  Publish a start page ({pg.file}) at {cfg.base_url}?", pg.enabled)
    if pg.enabled:
        pg.title = _ask(f"  Heading (Enter for {cfg.host})", pg.title)
        pg.intro = _ask("  Introduction, a sentence or two (Enter to skip)", pg.intro)
        while True:
            pg.home_url = _ask("  Link to your website (Enter to skip)", pg.home_url)
            if not pg.home_url or page_mod.home_href(pg.home_url):
                break
            print("  Please enter a full URL starting with https://")
            pg.home_url = ""
        while True:
            pg.contact = _ask("  Contact: email address or URL (Enter to skip)", pg.contact)
            if not pg.contact or page_mod.contact_href(pg.contact):
                break
            print("  Please enter an email address or a full URL.")
            pg.contact = ""
        print("  Mark the links to show there with: htlinks edit SLUG --list --comment \"...\"")

    saved = config_mod.save(cfg, path)
    print(f"\nSettings saved to {saved}")

    ws = Workspace(cfg)
    try:
        result = ws.initialize()
    except ftp_mod.TransferError as exc:
        print(f"Could not fetch {ftp.remote_file} yet: {exc}\nRun 'htlinks pull' once the connection works.")
        return 1
    _report_init(ws, result)
    return 0


def _report_init(ws: Workspace, result) -> None:
    if result.action == "downloaded":
        print(f"Downloaded the existing {ws.cfg.ftp.remote_file} into {ws.file}.")
    elif result.action == "local":
        print(f"The server has no {ws.cfg.ftp.remote_file}; using the local {ws.file}.")
    else:
        print(f"The server has no {ws.cfg.ftp.remote_file}; created a starter file at {ws.file}.")
    if result.adoptable:
        print(f"\nFound {len(result.adoptable)} redirect rule(s) not yet managed by htlinks:")
        for link in result.adoptable:
            print(f"  {link.slug:<20} {link.target}")
        if _confirm("Let htlinks manage them? (they stay where they are in the file)", True):
            ws.adopt()
            print("Adopted. Run 'htlinks push' to publish the change.")
    elif result.action != "downloaded":
        if _confirm("Upload it to the server now?", True):
            _push(ws)


def cmd_list(args) -> int:
    cfg = _load_config(args)
    doc = Workspace(cfg).load()
    if args.json:
        print(json.dumps([{**vars(l), "short_url": cfg.short_url(l.slug),
                           "short_urls": cfg.short_urls(l.slug)} for l in doc.links], indent=2))
        return 0
    if not doc.links:
        print("No links yet. Add one with: htlinks add <slug> <url>")
        return 0
    rows = [[l.slug, l.code, "yes" if l.forward_query else "", "yes" if l.listed else "", l.target, l.note]
            for l in doc.links]
    print(_table(rows, ["slug", "code", "query", "listed", "target", "note"]))
    return 0


def _resolve_image(
    cfg: Config,
    ws: Workspace,
    slug: str,
    target: str,
    listed: bool,
    *,
    existing: str = "",
    image_arg: str | None = None,
    no_image: bool = False,
    screenshot: bool = False,
    fetch_image: bool = False,
    newly_listed: bool = False,
) -> str:
    if not listed or no_image:
        return ""
    if screenshot:
        fname = preview_mod.safe_preview_filename(slug)
        dest = ws.previews / fname
        try:
            preview_mod.capture_screenshot(target, dest)
        except RuntimeError as exc:
            raise CLIError(str(exc)) from exc
        print(f"Captured preview screenshot: {dest}", file=sys.stderr)
        return f"/previews/{fname}"
    if image_arg is not None:
        return image_arg
    if fetch_image or (newly_listed and not existing and cfg.page.auto_og_image):
        found = preview_mod.fetch_og_image(target)
        if found:
            print(f"Found preview image: {found}", file=sys.stderr)
            return found
        if fetch_image:
            print("No og:image found on target page.", file=sys.stderr)
    return existing


def cmd_add(args) -> int:
    cfg = _load_config(args)
    ws = Workspace(cfg)
    doc = ws.load()
    if args.url is None:
        slug, url = random_slug({l.key for l in doc.links}), args.slug_or_url
    else:
        slug, url = args.slug_or_url, args.url
    listed = args.list or args.comment is not None or args.image is not None or args.screenshot
    image = _resolve_image(
        cfg, ws, slug, url, listed,
        image_arg=args.image,
        no_image=args.no_image,
        screenshot=args.screenshot,
        newly_listed=listed,
    )
    link = doc.add(Link(slug, url, args.code or cfg.default_code, args.query, args.note or "",
                        listed, args.comment or "", image))
    ws.save(doc)
    print(cfg.short_url(link.slug))
    _page_hint(cfg, link)
    if args.push:
        _push(ws)
    return 0


def _page_hint(cfg: Config, link: Link) -> None:
    if link.listed and not cfg.page.enabled:
        print("Note: the start page is switched off, so the link is not shown anywhere yet. "
              "Turn it on with 'htlinks setup' or in the app's settings.", file=sys.stderr)


def cmd_edit(args) -> int:
    cfg = _load_config(args)
    ws = Workspace(cfg)
    doc = ws.load()
    old = doc.get(args.slug)
    if old is None:
        raise CLIError(f"No link named '{args.slug}'.")
    slug = args.rename or old.slug
    target = args.url or old.target
    listed_trigger = args.comment is not None or args.image is not None or args.screenshot or args.fetch_image
    listed = (old.listed or listed_trigger) if args.list is None else args.list
    image = _resolve_image(
        cfg, ws, slug, target, listed,
        existing=old.image,
        image_arg=args.image,
        no_image=args.no_image,
        screenshot=args.screenshot,
        fetch_image=args.fetch_image,
        newly_listed=(listed and not old.listed),
    )
    new = Link(
        slug,
        target,
        args.code or old.code,
        old.forward_query if args.query is None else args.query,
        old.note if args.note is None else args.note,
        listed,
        old.comment if args.comment is None else args.comment,
        image,
    )
    new = doc.update(old.slug, new)
    ws.save(doc)
    print(f"Updated {cfg.short_url(new.slug)}")
    _page_hint(cfg, new)
    if args.push:
        _push(ws)
    return 0


def cmd_rm(args) -> int:
    cfg = _load_config(args)
    ws = Workspace(cfg)
    doc = ws.load()
    for slug in args.slugs:
        doc.remove(slug)
        print(f"Removed {slug}")
    ws.save(doc)
    if args.push:
        _push(ws)
    return 0


def cmd_pull(args) -> int:
    ws = Workspace(_load_config(args))
    try:
        found = ws.pull(force=args.force)
    except SyncConflict as exc:
        print(exc.diff, file=sys.stderr)
        raise CLIError(f"{exc}\nUse --force to discard the local changes.") from exc
    if not found:
        raise CLIError(f"There is no {ws.cfg.ftp.remote_file} on the server.")
    print(f"Reloaded from the server into {ws.file}")
    adoptable = ws.load().adoptable()
    if adoptable:
        print(f"{len(adoptable)} redirect rule(s) outside the htlinks block; 'htlinks adopt' takes them over.")
    return 0


def cmd_push(args) -> int:
    ws = Workspace(_load_config(args))
    remote, page_remote, diff, changed = _preview(ws)
    if not changed:
        ws.push(remote=remote, page_remote=page_remote)  # only records that both are in sync
        print("Server already up to date.")
        return 0
    print(diff)
    if args.dry_run:
        return 0
    review = ws.cfg.review_before_publish and not args.yes
    if review and sys.stdin.isatty() and not _confirm("Upload this?", True):
        return 1
    try:
        ws.push(force=args.force, remote=remote, page_remote=page_remote, replace_page=args.replace_page)
    except SyncConflict as exc:
        raise _conflict(exc) from exc
    print("Published.")
    return 0


def cmd_diff(args) -> int:
    ws = Workspace(_load_config(args))
    print(_preview(ws)[2] or "No differences.")
    return 0


def cmd_page(args) -> int:
    cfg = _load_config(args)
    ws = Workspace(cfg)
    links = ws.load().links
    if args.output or args.open:
        html = page_mod.render(cfg, links)
        if args.output:
            path = Path(args.output)
        else:
            tmp_dir = Path(tempfile.mkdtemp(prefix="htlinks-"))
            path = tmp_dir / cfg.page.file
            if ws.previews.is_dir():
                shutil.copytree(ws.previews, tmp_dir / "previews", dirs_exist_ok=True)
                html = html.replace('src="/previews/', 'src="previews/')
        path.write_text(html, encoding="utf-8")
        print(f"Wrote {path}")
        if args.open:
            webbrowser.open(path.resolve().as_uri())
        return 0
    pg = cfg.page
    print(f"Start page: {'on' if pg.enabled else 'off'}"
          + (f", published as {cfg.short_url(pg.file)}" if pg.enabled else " (turn it on with 'htlinks setup')"))
    print(f"Heading:    {pg.title or cfg.host}")
    print(f"Website:    {page_mod.home_href(pg.home_url) or '-'}")
    print(f"Contact:    {page_mod.contact_href(pg.contact) or '-'}")
    shown = page_mod.listed(links)
    if not shown:
        print("\nNo links are listed. List one with: htlinks edit SLUG --list --comment \"...\"")
        return 0
    print()
    print(_table([[l.slug, l.comment] for l in shown], ["listed", "comment"]))
    return 0


def cmd_status(args) -> int:
    cfg = _load_config(args)
    ws = Workspace(cfg)
    print(f"Site:      {cfg.base_url}")
    if cfg.base_urls[1:]:
        print(f"Also at:   {', '.join(cfg.base_urls[1:])}")
    print(f"File:      {ws.file}")
    print(f"Server:    {cfg.ftp.user}@{cfg.ftp.host}:{cfg.ftp.remote_dir.rstrip('/')}/{cfg.ftp.remote_file}")
    if not ws.exists():
        print("State:     no local copy yet (run 'htlinks pull')")
        return 0
    print(f"Links:     {len(ws.load().links)}")
    print(f"Last sync: {ws.last_sync() or 'never'}")
    print(f"State:     {'unpublished local changes' if ws.has_local_changes() else 'in sync'}")
    if cfg.page.enabled:
        n = len(page_mod.listed(ws.load().links))
        print(f"Page:      {cfg.short_url(cfg.page.file)}, {n} link{'s' if n != 1 else ''} listed"
              + (", not published yet" if ws.page_changed() else ""))
    else:
        print("Page:      off")
    print(f"Logs:      {cfg.logs.dir + ' (' + cfg.log_pattern + ')' if cfg.logs.dir else 'not configured'}")
    return 0


def cmd_adopt(args) -> int:
    ws = Workspace(_load_config(args))
    moved = ws.adopt()
    if not moved:
        print("Nothing to adopt.")
        return 0
    for link in moved:
        print(f"Adopted {link.slug}")
    if args.push:
        _push(ws)
    return 0


def cmd_stats(args) -> int:
    cfg = _load_config(args)
    if not cfg.logs.dir:
        raise CLIError("No log folder configured. Set one with 'htlinks setup' or in the app.")
    files = logstats.log_files(cfg.logs.dir, cfg.log_patterns)
    if not files:
        raise CLIError(f"No files matching '{cfg.log_pattern}' in {cfg.logs.dir}.")
    doc = Workspace(cfg).load()
    slugs = [l.slug for l in doc.links]
    include_bots = args.bots or not cfg.logs.exclude_bots
    multi = len(cfg.hosts) > 1
    hosts = logstats.files_by_host(cfg.logs.dir, cfg.hosts) if multi else None
    report = logstats.collect(files, slugs, logstats.since_days(args.days), include_bots, hosts)

    if args.json:
        out = {
            "from": report.start and report.start.isoformat(),
            "to": report.end and report.end.isoformat(),
            "links": [{
                "slug": s.slug, "clicks": s.clicks, "visitors": s.unique, "bots": s.bots,
                "last": s.last and s.last.isoformat(),
                "referrers": dict(s.referrers.most_common(10)),
                "by_day": {d.isoformat(): n for d, n in sorted(s.by_day.items())},
                **({"by_host": {h: s.by_host.get(h, 0) for h in cfg.hosts}} if multi else {}),
            } for s in report.ranked() if not args.slug or s.slug.lower() == args.slug.lower()],
        }
        print(json.dumps(out, indent=2))
        return 0

    span = (f"{report.start:%Y-%m-%d} to {report.end:%Y-%m-%d}" if report.start else "no entries")
    print(f"{report.files} log file(s), {span}" + ("" if include_bots else "; bots excluded"))
    if args.slug:
        st = report.stats.get(doc.get(args.slug).slug if doc.get(args.slug) else "")
        if st is None:
            raise CLIError(f"No link named '{args.slug}'.")
        print(f"\n{cfg.short_url(st.slug)}: {st.clicks} clicks, ~{st.unique} visitors, {st.bots} bot requests")
        if multi:
            print("  " + ",  ".join(f"{h}: {st.by_host.get(h, 0)}" for h in cfg.hosts))
        if st.referrers:
            print("\nReferrers")
            print(_table([[r, n] for r, n in st.referrers.most_common(15)], ["from", "clicks"]))
        if st.by_day:
            peak = max(st.by_day.values())
            print("\nBy day")
            for d, n in sorted(st.by_day.items()):
                print(f"  {d}  {n:>5}  {'#' * max(1, round(40 * n / peak))}")
        return 0
    host_cols = cfg.hosts if multi else []
    rows = [[s.slug, s.clicks, *(s.by_host.get(h, 0) for h in host_cols), s.unique, s.bots,
             f"{s.last:%Y-%m-%d %H:%M}" if s.last else "-"]
            for s in report.ranked()]
    print()
    print(_table(rows, ["slug", "clicks", *host_cols, "visitors", "bots", "last click"]))
    if report.not_found and args.misses:
        print("\nMost requested unknown paths (404)")
        print(_table([[p, n] for p, n in report.not_found.most_common(10)], ["path", "hits"]))
    return 0


def _pick_hosts(cfg: Config, host: str | None) -> list[str]:
    if not host:
        return cfg.hosts
    want = host.lower().strip()
    if want not in cfg.hosts:
        raise CLIError(f"'{host}' is not one of this site's domains: {', '.join(cfg.hosts)}")
    return [want]


def cmd_check(args) -> int:
    from .check import check, check_host

    cfg = _load_config(args)
    doc = Workspace(cfg).load()
    links = [doc.get(s) for s in args.slugs] if args.slugs else doc.links
    if None in links:
        raise CLIError("Unknown slug: " + ", ".join(s for s, l in zip(args.slugs, links) if l is None))
    hosts = _pick_hosts(cfg, args.host)
    failed = 0
    for host in hosts:
        if len(hosts) > 1:
            print(f"{host}")
        problem = check_host(cfg.short_url("", host))
        if problem:
            failed += len(links)
            print(f"FAIL  {host}: {problem}; skipped {len(links)} link{'s' if len(links) != 1 else ''}")
            continue
        for link in links:
            res = check(cfg.short_url(link.slug, host), link)
            failed += not res.ok
            print(f"{'ok  ' if res.ok else 'FAIL'}  {link.slug:<20} {res.message}")
    return 1 if failed else 0


def cmd_url(args) -> int:
    cfg = _load_config(args)
    doc = Workspace(cfg).load()
    link = doc.get(args.slug)
    if link is None:
        raise CLIError(f"No link named '{args.slug}'.")
    hosts = _pick_hosts(cfg, args.host) if args.host or args.all else [cfg.host]
    for host in hosts:
        print(cfg.short_url(link.slug, host))
    return 0


def cmd_config(args) -> int:
    path = args.config or config_mod.config_path()
    if args.action == "path":
        print(path)
        return 0
    cfg = config_mod.load(path)
    if cfg is None:
        raise CLIError(f"No settings at {path} yet. Run 'htlinks setup'.")
    data = cfg.to_dict()
    if data["ftp"]["password"]:
        data["ftp"]["password"] = "********"
    print(json.dumps(data, indent=2))
    return 0


def cmd_gui(args) -> int:
    try:
        from .gui import run
    except ImportError as exc:
        raise CLIError(f"The desktop app needs PySide6 ({exc}). Install it with: pip install PySide6-Essentials") from exc

    return run(args.config)


def cmd_desktop(args) -> int:
    from . import desktop

    try:
        paths = desktop.uninstall() if args.remove else desktop.install()
    except RuntimeError as exc:
        raise CLIError(str(exc)) from exc
    verb = "Removed" if args.remove else "Installed"
    for p in paths:
        print(f"{verb} {p}")
    if not paths:
        print("Nothing to remove.")
    return 0


# -- argument parsing ----------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="htlinks",
        description="Manage short links that live in an Apache .htaccess file, uploaded over FTP.",
    )
    p.add_argument("--version", action="version", version=f"htlinks {__version__}")
    p.add_argument("--config", type=Path, help="settings file to use (default: per-user config folder)")
    sub = p.add_subparsers(dest="command", metavar="command")

    def cmd(name, func, help_):
        sp = sub.add_parser(name, help=help_, description=help_)
        sp.set_defaults(func=func)
        return sp

    cmd("setup", cmd_setup, "first-time setup: site, FTP access, optional log folder")
    sp = cmd("list", cmd_list, "show all links")
    sp.add_argument("--json", action="store_true")

    code_help = "redirect code: " + ", ".join(f"{c} {h}" for c, h in CODE_HELP.items())
    sp = cmd("add", cmd_add, "add a link: add [SLUG] URL (slug is generated if left out)")
    sp.add_argument("slug_or_url", metavar="SLUG")
    sp.add_argument("url", nargs="?", metavar="URL")
    sp.add_argument("--code", type=int, choices=CODES, help=code_help)
    sp.add_argument("--query", action="store_true", help="pass the visitor's ?query on to the target")
    sp.add_argument("--note", help="a private note stored with the link")
    sp.add_argument("--list", action="store_true", help="show the link on the start page")
    sp.add_argument("--comment", help="public text shown with the link on the start page (implies --list)")
    sp.add_argument("--image", help="custom preview image URL for the link on the start page (implies --list)")
    sp.add_argument("--no-image", action="store_true", help="do not assign or auto-fetch a preview image")
    sp.add_argument("--screenshot", action="store_true",
                    help="capture a screenshot of the destination page as the preview image (implies --list)")
    sp.add_argument("--push", action="store_true", help="publish right away")

    sp = cmd("edit", cmd_edit, "change a link")
    sp.add_argument("slug")
    sp.add_argument("--url")
    sp.add_argument("--rename", metavar="NEW_SLUG")
    sp.add_argument("--code", type=int, choices=CODES)
    sp.add_argument("--query", action=argparse.BooleanOptionalAction, default=None)
    sp.add_argument("--note")
    sp.add_argument("--list", action=argparse.BooleanOptionalAction, default=None,
                    help="show the link on the start page, or take it off again")
    sp.add_argument("--comment", help="public text shown with the link on the start page (implies --list)")
    sp.add_argument("--image", help="custom preview image URL for the link on the start page (implies --list)")
    sp.add_argument("--no-image", action="store_true", help="remove the preview image and skip auto-fetch")
    sp.add_argument("--fetch-image", action="store_true",
                    help="fetch the destination page's og:image as the preview image (implies --list)")
    sp.add_argument("--screenshot", action="store_true",
                    help="capture a screenshot of the destination page as the preview image (implies --list)")
    sp.add_argument("--push", action="store_true")

    sp = cmd("rm", cmd_rm, "remove links")
    sp.add_argument("slugs", nargs="+", metavar="SLUG")
    sp.add_argument("--push", action="store_true")

    sp = cmd("pull", cmd_pull, "reload the .htaccess from the server, replacing the working copy")
    sp.add_argument("--force", action="store_true", help="discard unpublished local changes")
    sp = cmd("push", cmd_push, "show the changes and upload the .htaccess (and the start page, if on)")
    sp.add_argument("--force", action="store_true", help="overwrite even if the server copy changed")
    sp.add_argument("--replace-page", action="store_true",
                    help="replace an index.html on the server that htlinks did not write")
    sp.add_argument("--dry-run", "-n", action="store_true", help="only show the diff")
    sp.add_argument("--yes", "-y", action="store_true",
                    help="do not ask (always the case when review_before_publish is off)")
    cmd("diff", cmd_diff, "compare the local copy with the server")
    cmd("status", cmd_status, "where things are and whether they are in sync")
    sp = cmd("adopt", cmd_adopt, "take over redirect rules written outside the htlinks block")
    sp.add_argument("--push", action="store_true")

    sp = cmd("page", cmd_page, "the start page: its settings and listed links, or a local preview")
    sp.add_argument("--open", action="store_true", help="build the page and open it in the browser")
    sp.add_argument("--output", "-o", metavar="FILE", help="write the page to FILE")

    sp = cmd("stats", cmd_stats, "click statistics from the access logs")
    sp.add_argument("slug", nargs="?", help="details for one link")
    sp.add_argument("--days", type=int, default=30, help="look back this many days (0 = all, default 30)")
    sp.add_argument("--bots", action="store_true", help="count bots and link-preview fetchers too")
    sp.add_argument("--misses", action="store_true", help="also list the most requested unknown paths")
    sp.add_argument("--json", action="store_true")

    sp = cmd("check", cmd_check, "request each short URL on every domain and verify the redirect")
    sp.add_argument("slugs", nargs="*", metavar="SLUG")
    sp.add_argument("--host", help="check only this domain (base URL or one of the aliases)")

    sp = cmd("url", cmd_url, "print a link's short URL")
    sp.add_argument("slug")
    sp.add_argument("--host", help="on this domain instead of the base URL's")
    sp.add_argument("--all", action="store_true", help="on every domain, base URL first")

    sp = cmd("config", cmd_config, "show the settings, or where they are stored")
    sp.add_argument("action", nargs="?", choices=["show", "path"], default="show")
    cmd("gui", cmd_gui, "open the desktop app")
    sp = cmd("install-desktop", cmd_desktop, "add the desktop app to your application menu (Linux)")
    sp.add_argument("--remove", action="store_true", help="take the menu entry away again")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    try:
        return args.func(args)
    except (CLIError, LinkError, SyncConflict, ftp_mod.TransferError, FileNotFoundError) as exc:
        print(f"htlinks: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
        return 130
