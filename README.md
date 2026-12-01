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
- **Optional start page**: a small `index.html` for the bare domain that points to your
  website, offers a contact link and lists the short links you pick.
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
4. **Start page** (optional): see [Start page](#start-page).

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
htlinks edit talk --comment "Slides of my 2026 talk"     # list it on the start page
htlinks edit talk --no-list                              # and take it off again
```

Other commands:

| Command | What it does |
|---|---|
| `htlinks pull` | Reload the server's `.htaccess` into the working copy (refuses to drop unpublished local changes without `--force`) |
| `htlinks diff` | Compare your working copy with the server |
| `htlinks status` | Settings in use, number of links, sync state |
| `htlinks adopt` | Take over redirect rules written outside the htlinks section |
| `htlinks page [--open] [-o FILE]` | Show the start page settings and listed links, or build the page locally for a preview |
| `htlinks stats [SLUG] [--days N] [--bots] [--json]` | Click statistics |
| `htlinks check [SLUG ...] [--host H]` | Request each short URL on every domain and confirm it redirects to the right place |
| `htlinks url SLUG [--host H \| --all]` | Print a link's short URL, on another domain, or on all of them |
| `htlinks config [path]` | Show the settings (password masked) or where they are stored |
| `htlinks install-desktop` | Add the desktop app to the application menu (Linux) |

`htlinks <command> --help` explains the options.

## How the file is managed

htlinks owns one clearly marked section of the file and nothing else:

```apache
# BEGIN htlinks -- managed by htlinks; edits inside this block are overwritten
# spring flyer
RewriteRule ^promo/?$ https://shop.example.org [R=307,NE,QSA,NC,L]
#+ Slides of my 2026 talk
RewriteRule ^talk/?$  https://slides.example.org/2026/talk [R=302,NE,QSD,NC,L]
# END htlinks
```

A `#` line above a rule is that link's private note. A `#+` line lists the link
on the [start page](#start-page), with the text as its public comment.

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

## Start page

A domain that only serves short links answers its bare address with
"403 Forbidden". Switch on the start page (Settings → Start page, or
`htlinks setup`) and htlinks publishes a small `index.html` there instead:

- the heading (your domain, unless you set another) and an optional introduction,
- a link to your website and a contact link (an email address or a URL),
- a link to the htlinks source code, which you can turn off,
- the short links you chose to list, each with a public comment.

Links are private until you list them: in the app, tick *Show this link on the
start page* in the link editor (or right-click a link), on the command line use
`--list` or `--comment "..."` with `add` and `edit`. Listed links show a dot in
the app and `yes` under *listed* in `htlinks list`. A link's note stays private;
only its comment is published.

The page is a single file without scripts, fonts or images from elsewhere, light
or dark following the visitor's system. It is built from your links and settings
and published together with the `.htaccess`: changing a listed link or a page
setting shows up as an unpublished change, and the publish preview shows the
page's diff too. *Preview in browser* in Settings, or `htlinks page --open`,
builds it locally first.

htlinks only ever replaces an `index.html` it wrote itself. If the server has
another one, publishing stops and asks (`htlinks push --replace-page`); the
replaced file is kept in `backups/`. Switching the start page off stops the
updates but does not delete the file on the server.

If your `.htaccess` sends `X-Robots-Tag: noindex` for the whole site, as the
starter file does, search engines leave the start page out as well.

## Several domains, one set of links

If more than one domain points at the same folder on the server, they all serve
the same `.htaccess`, so every short link works on each of them. Tell htlinks
about the others under *Also answers at* in Settings (or `aliases` in the
settings file; up to three), and it treats them as one site:

- The **base URL** is the address htlinks hands out by default. In the app, a
  row of domain buttons above the link list picks the domain that copying,
  *Open short URL* and the details panel use; right-click a link for
  *Copy short URL on …* the other domains. On the command line:
  `htlinks url SLUG --host other.example` / `--all`.
- `htlinks check` asks every domain, and says once if a domain does not answer
  or has no valid certificate yet.
- **Statistics** read the log files of every domain, and `htlinks stats` shows
  the clicks per domain next to the total.
- The **start page** is one file served on every domain. It shows the short
  links on the domain the visitor came in on, and its "Also at" line links to
  the page on each other domain, so visitors can pick which address the copy
  buttons hand out. Without JavaScript it shows the base URL's links.
- A new `.htaccess` that htlinks writes for you includes the other domains in its
  optional force-HTTPS rule, and keeps each domain's own name. A rule that sends
  every host to the base URL would stop the other domains from working.

Each domain needs its own certificate in your hosting panel. If one domain
should have different links, give it its own folder and its own htlinks setup
(`--config FILE`) instead.

## The working folder

```
<working folder>/
  .htaccess              your working copy (edited by the app and the CLI)
  .htlinks-state.json    fingerprints of the versions last synced with the server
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
With several domains there is one pattern per domain; several patterns are
separated by commas.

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
| `aliases` | `[]` | Up to three other domains serving the same links, e.g. `["https://example.net/"]` |
| `local_file` | `.htaccess` | Name of the working copy in the working folder |
| `keep_backups` | `30` | How many backups to keep |
| `default_code` | `302` | Redirect type for new links |
| `appearance` | `system` | `system`, `light` or `dark` |
| `review_before_publish` | `true` | Show the diff and ask before uploading (app and `htlinks push`) |
| `ftp.tls` | `require` | `require` (FTPS only), `auto` (FTPS if offered), `off` (plain FTP) |
| `ftp.verify_tls` | `true` | Turn off only for self-signed certificates |
| `ftp.remote_file` | `.htaccess` | File name on the server |
| `logs.exclude_bots` | `true` | Default for the statistics bot filter |
| `page.enabled` | `false` | Publish the start page |
| `page.file` | `index.html` | Its file name on the server |
| `page.title` | *(host name)* | Heading and browser title |
| `page.intro` | | A sentence or two under the heading |
| `page.home_url`, `page.home_label` | | Link to your website; the label defaults to its host name |
| `page.contact` | | Email address or URL behind the "Contact" link |
| `page.source_link` | `true` | Footer link to the htlinks source code |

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

The core (`htaccess.py`, `workspace.py`, `ftp.py`, `page.py`, `logstats.py`) has no
third-party dependencies; `cli.py` and `gui.py` are thin layers on top.

### Development process

Built on Linux in VS Code. I write very little code by hand and read the codebase selectively. Initial implementation leans on Claude Code (Opus or Fable), followed by OpenCode with various models via OpenRouter—often Gemini Neon as the main driver—for architecture reviews, bug hunting, detailed architecture and refactoring. Everything else is done manually with the usual tools.

## License

MIT, see [LICENSE](LICENSE).
