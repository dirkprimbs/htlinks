# htlinks

A URL shortener that is nothing but an Apache `.htaccess` file.

htlinks keeps your short links as plain `RewriteRule` redirects in the
`.htaccess` of a domain and uploads that one file over FTP or FTPS. There is
no database, no PHP and no server-side code: Apache answers every short link
by itself. You get a desktop app and a command-line tool that share the same
settings and working copy.

```
https://example.com/talk  →  https://slides.example.org/2026/very/long/path
```

![htlinks desktop app](docs/screenshot.png)

- **Desktop app and CLI**, both included, same settings.
- **Guided first start**: site address, working folder, FTP access, optional log folder.
- **Uses what is already there**: an existing `.htaccess` is downloaded and kept intact;
  existing redirect rules can be taken over. With no file on the server, a small
  working one is created.
- **Safe uploads**: shows the diff first, refuses to overwrite a server copy that
  changed behind your back, keeps backups of every replaced version.
- **Click statistics** from your Apache access logs, if you keep a copy of them locally.
- **Light and dark**, following your desktop, with proper HiDPI and Wayland support (Qt 6).

## Install

```bash
pipx install git+https://github.com/dirkprimbs/htlinks
# or
uv tool install git+https://github.com/dirkprimbs/htlinks
```

This needs Python 3.10 or newer and pulls in Qt for Python (PySide6) for the
desktop app; the command-line tool works without it.

On Linux, add the app to your application menu with:

```bash
htlinks install-desktop          # htlinks install-desktop --remove to undo
```

Optional: install with the `keyring` extra to keep the FTP password in your
system keychain instead of the settings file:

```bash
pipx install "htlinks[keyring] @ git+https://github.com/dirkprimbs/htlinks"
```

From a checkout: `pip install -e .`

## First start

Run `htlinks-gui` (or `htlinks gui`). A short guided setup asks for:

1. **Your short-link site**: the base URL (e.g. `https://example.com/`), a local
   working folder, and the default redirect type.
2. **FTP access**: host, port, user, password, encryption, and the folder on the
   server that holds the site's `.htaccess` (the document root as the FTP account
   sees it). *Test connection* tells you whether the file is there.
3. **Statistics** (optional): a local folder with the site's Apache access logs.

Then htlinks connects to the server:

- If a `.htaccess` exists, it is downloaded and used as is. Redirect rules it finds
  outside its own section are listed, and you can let htlinks manage them.
- If there is none, a minimal working file is created and you can publish it right away.

Prefer the terminal? `htlinks setup` asks the same questions.

## Everyday use

In the app: **New link**, edit with a double-click or Enter, then **Publish**. The
publish dialog shows exactly what will change on the server, and the badge at the
top tells you whether there are unpublished changes. Select a link to see its
details and clicks; right-click to copy or open it.

Shortcuts: Ctrl+N new link, Ctrl+F search, Ctrl+C copy short URL, Delete,
Ctrl+S publish, F5 reload from server.

**Reload from server** replaces your working copy with the file that is live on the
server. You need it only when the file was changed somewhere else (another computer,
your hosting panel). It asks first if you have unpublished changes, and keeps your
copy in `backups/`.

To publish without the review step, untick *Show the changes and ask before
publishing* in Settings (or set `review_before_publish` to `false`). The
safety check against changes made elsewhere on the server still applies.

On the command line:

```bash
htlinks add talk https://slides.example.org/2026/talk   # explicit short name
htlinks add https://example.org/some/page               # random short name
htlinks add promo https://shop.example.org --code 307 --query --note "spring flyer"
htlinks list
htlinks edit talk --url https://slides.example.org/2026/talk-v2
htlinks rm promo
htlinks push            # shows the diff, asks (unless review is off), uploads
htlinks add x https://example.org --push                 # add and publish in one go
```

Other commands:

| Command | What it does |
|---|---|
| `htlinks pull` | Reload the server's `.htaccess` into the working copy (refuses to drop unpublished local changes without `--force`) |
| `htlinks diff` | Compare your working copy with the server |
| `htlinks status` | Settings in use, number of links, sync state |
| `htlinks adopt` | Take over redirect rules written outside the htlinks section |
| `htlinks stats [SLUG] [--days N] [--bots] [--json]` | Click statistics |
| `htlinks check [SLUG ...]` | Request each short URL and confirm it redirects to the right place |
| `htlinks config [path]` | Show the settings (password masked) or where they are stored |
| `htlinks install-desktop` | Add the desktop app to the application menu (Linux) |

`htlinks <command> --help` explains the options.

## How the file is managed

htlinks owns one clearly marked section of the file and nothing else:

```apache
# BEGIN htlinks -- managed by htlinks; edits inside this block are overwritten
# spring flyer
RewriteRule ^promo/?$ https://shop.example.org [R=307,NE,QSA,NC,L]
RewriteRule ^talk/?$  https://slides.example.org/2026/talk [R=302,NE,QSD,NC,L]
# END htlinks
```

Everything outside the markers (headers, other rules, comments) is preserved
byte for byte. When htlinks creates the section, it goes directly after the
first `RewriteEngine On`.

The rule flags:

| Flag | Meaning |
|---|---|
| `R=302` | The redirect type. 302/307 are temporary; 301/308 are permanent and cached by browsers indefinitely, so a changed target may never reach people who already clicked. Use permanent codes only for links that will never change. |
| `NE` | Send the target exactly as written; otherwise `#fragment` would be mangled. |
| `QSD` / `QSA` | Drop the visitor's `?query`, or pass it on to the target ("pass query string" option). |
| `NC` | Short names match regardless of capitalization. A trailing slash is accepted too. |
| `L` | Stop processing further rules. |

Short names may use letters, digits and `. _ ~ -`, and `/` for nested names like
`talks/2026`. They cannot start with a dot, so they never touch `/.well-known/`
(certificate renewal) or hidden files. Targets are percent-encoded where needed,
and `%` and `$` are escaped, because mod_rewrite would otherwise treat `%20` or
`$1` as back-references.

## The working folder

```
<working folder>/
  .htaccess              your working copy (edited by the app and the CLI)
  .htlinks-state.json    fingerprint of the version last synced with the server
  backups/               every version replaced by a reload or publish (newest 30 kept)
```

Before uploading, htlinks downloads the server copy and compares it with the
version it last synced. If someone changed the file on the server in the meantime
(in a hosting panel, for example), it stops and shows you the difference instead
of overwriting it. Uploads go to a temporary name first and are renamed into
place, so Apache never reads a half-written file.

## Statistics

Point htlinks at a local folder of Apache access logs (Common or Combined Log
Format, plain, `.gz` or `.bz2`; extra fields at the end of a line are fine). A
**file pattern** picks the files that belong to this site. By default it is
derived from the host name, so for `example.com` it is `*example[._]com*`, which
matches both `access.example.com.log` and `access_log_example_com_2026-01-01.gz`.

A click is a `GET` to a short name that the server answered with a redirect.
Bots, link checkers and link-preview fetchers (search engines, social networks,
fediverse servers, chat apps) are left out unless you ask for them. Without
that filter, one post on a social network can easily look like hundreds of clicks.
*Visitors* is an estimate: distinct IP and user-agent pairs per day.

htlinks does not download logs; it reads whatever is in the folder. Many hosts
let you fetch logs over FTP, and a scheduled `lftp mirror` or `rsync` keeps such
a folder current.

## Settings

Settings live in one JSON file per user:

| OS | Location |
|---|---|
| Linux | `~/.config/htlinks/config.json` (or `$XDG_CONFIG_HOME/htlinks/`) |
| macOS | `~/Library/Application Support/htlinks/config.json` |
| Windows | `%APPDATA%\htlinks\config.json` |

The file is created readable only by you. Use `--config FILE` or the
`HTLINKS_CONFIG` environment variable to keep several independent setups,
e.g. one per domain.

The FTP password can be kept in the settings file, in the system keyring
(`htlinks[keyring]`), or read from the `HTLINKS_FTP_PASSWORD` environment variable.
That variable always takes precedence, which is handy for scripts and CI.

Settings you might want to change by hand:

| Key | Default | Meaning |
|---|---|---|
| `local_file` | `.htaccess` | Name of the working copy in the working folder |
| `keep_backups` | `30` | How many backups to keep |
| `default_code` | `302` | Redirect type for new links |
| `appearance` | `system` | `system`, `light` or `dark` |
| `review_before_publish` | `true` | Show the diff and ask before uploading (app and `htlinks push`) |
| `ftp.tls` | `require` | `require` (FTPS only), `auto` (FTPS if offered), `off` (plain FTP) |
| `ftp.verify_tls` | `true` | Turn off only for self-signed certificates |
| `ftp.remote_file` | `.htaccess` | File name on the server |
| `logs.exclude_bots` | `true` | Default for the statistics bot filter |

## When to use something else

htlinks is deliberately small: no code runs on the server, so there is nothing
there to patch or exploit. The trade-off is that clicks are only counted from
logs, and links change only when you publish.

If you would rather run a full shortener on your server (web admin, live
statistics, API, browser extensions) and are happy to host PHP and a database,
look at the established self-hosted options:

- [YOURLS](https://yourls.org/): the long-standing standard, PHP and MySQL, with a large plugin ecosystem.
- [Shlink](https://shlink.io/): a modern PHP shortener with a REST API and a separate web client.

If your site is on Netlify or Cloudflare, their built-in redirect files
(`_redirects`, Bulk Redirects) do the same job as the htlinks file on Apache.

## Requirements on the server

- Apache with `mod_rewrite`, and `AllowOverride` permitting `FileInfo` for the
  directory (true for practically every shared host that allows `.htaccess`).
- FTP or FTPS access to the document root. SFTP is not supported.

A domain used only for short links works best, but htlinks happily shares a
`.htaccess` with an existing site. Just keep short names from colliding with
real paths: a short-link rule wins over a page of the same name.

## Development

```bash
pip install -e .
python -m unittest discover -s tests
```

The core (`htaccess.py`, `workspace.py`, `ftp.py`, `logstats.py`) has no
third-party dependencies; `cli.py` and `gui.py` are thin layers on top.

## License

MIT, see [LICENSE](LICENSE).
