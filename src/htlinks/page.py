"""The start page: a small index.html for the short-link domain.

Without it, the bare domain answers with "403 Forbidden" or an empty listing.
The page says whose links these are, points home, offers a contact link and
lists the short links that were marked as listed, each with its public comment.

It is one self-contained file: no scripts, no fonts or images from elsewhere,
light and dark following the visitor's system. The output depends only on the
settings and the links, so the same input always gives the same bytes; that is
how htlinks knows whether the published copy is current.
"""

from __future__ import annotations

from html import escape
from urllib.parse import quote, urlsplit

from .config import Config
from .htaccess import Link

SOURCE_URL = "https://github.com/dirkprimbs/htlinks"

# How htlinks recognises a page it wrote, so it never replaces someone
# else's index.html without asking.
GENERATOR = '<meta name="generator" content="htlinks">'

_ICON = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect x="4" y="4" width="56" height="56" rx="14" fill="#2a78d6"/>'
    '<path d="M27 37l12-12M30 23h11v11" fill="none" stroke="#fff" stroke-width="4.5" '
    'stroke-linecap="round" stroke-linejoin="round"/>'
    '<path d="M33 41v2a4 4 0 0 1-4 4H21a4 4 0 0 1-4-4v-8a4 4 0 0 1 4-4h2" fill="none" stroke="#fff" '
    'stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round" opacity=".75"/></svg>'
)

_CSS = """\
:root {
  color-scheme: light dark;
  --bg: #f5f5f3; --surface: #ffffff; --border: #dedcd7; --hover: #c9c7c1;
  --text: #141413; --muted: #5f5e5a; --faint: #8a8984; --accent: #2367bd;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #18181a; --surface: #212124; --border: #38383d; --hover: #55555c;
    --text: #efefec; --muted: #a9a8a2; --faint: #85847f; --accent: #74aef0;
  }
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0; min-height: 100vh; display: flex; flex-direction: column;
  background: var(--bg); color: var(--text);
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
}
main { flex: 1; width: 100%; max-width: 44rem; margin: 0 auto; padding: 14vh 1.25rem 3rem; }
h1 { margin: 0; font-size: clamp(1.9rem, 6vw, 2.75rem); line-height: 1.15; letter-spacing: -0.02em; overflow-wrap: anywhere; }
.intro { margin: 0.9rem 0 0; max-width: 34rem; font-size: 1.1rem; color: var(--muted); }
.home { margin: 1.4rem 0 0; }
.home a { font-weight: 600; text-decoration: none; }
.home a:hover { text-decoration: underline; }
a { color: var(--accent); }
a:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; border-radius: 4px; }
h2 { margin: 3.2rem 0 0.8rem; font-size: 0.75rem; font-weight: 600; letter-spacing: 0.08em; text-transform: uppercase; color: var(--faint); }
ul { list-style: none; margin: 0; padding: 0; display: grid; gap: 0.6rem; }
li a {
  display: grid; grid-template-columns: 1fr auto; gap: 0.15rem 1rem; align-items: baseline;
  padding: 0.95rem 1.1rem; background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
  color: inherit; text-decoration: none; transition: border-color 0.15s, transform 0.15s;
}
li a:hover { border-color: var(--hover); transform: translateY(-1px); }
.short { font-family: ui-monospace, "SF Mono", "Cascadia Mono", Menlo, Consolas, monospace; font-size: 0.95rem; color: var(--faint); overflow-wrap: anywhere; }
.short b { font-weight: 600; color: var(--accent); }
.dest { font-size: 0.85rem; color: var(--faint); white-space: nowrap; }
.comment { grid-column: 1 / -1; color: var(--text); }
footer { width: 100%; max-width: 44rem; margin: 0 auto; padding: 1.5rem 1.25rem 2rem; font-size: 0.875rem; color: var(--faint); }
footer a { color: var(--muted); text-decoration: none; }
footer a:hover { color: var(--text); text-decoration: underline; }
footer span + span::before { content: "·"; margin: 0 0.6em; }
@media (max-width: 30rem) {
  main { padding-top: 8vh; }
  li a { grid-template-columns: 1fr; }
  .dest { order: 1; }
}
@media (prefers-reduced-motion: reduce) { li a { transition: none; } li a:hover { transform: none; } }
"""


def is_ours(data: bytes | None) -> bool:
    """True if data is a start page written by htlinks."""
    return data is not None and GENERATOR.encode() in data


def contact_href(value: str) -> str | None:
    """Turn the contact setting into a link target; None if it is unusable."""
    value = value.strip()
    if not value:
        return None
    if value.lower().startswith("mailto:"):
        return value
    if urlsplit(value).scheme in ("http", "https"):
        return value if urlsplit(value).netloc else None
    if "@" in value and "/" not in value and " " not in value:
        return "mailto:" + value
    return None


def home_href(value: str) -> str | None:
    value = value.strip()
    parts = urlsplit(value)
    return value if parts.scheme in ("http", "https") and parts.netloc else None


def _host(url: str) -> str:
    host = urlsplit(url).hostname or ""
    return host[4:] if host.startswith("www.") else host


def listed(links: list[Link]) -> list[Link]:
    return [l for l in links if l.listed]


def render(cfg: Config, links: list[Link]) -> str:
    p = cfg.page
    site = cfg.host
    title = p.title.strip() or site
    out = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        GENERATOR,
        f"<title>{escape(title)}</title>",
        f'<link rel="icon" href="data:image/svg+xml,{quote(_ICON)}">',
        f"<style>\n{_CSS}</style>",
        "</head>",
        "<body>",
        "<main>",
        f"<h1>{escape(title)}</h1>",
    ]
    if p.intro.strip():
        out.append(f'<p class="intro">{escape(p.intro.strip())}</p>')
    home = home_href(p.home_url)
    home_label = p.home_label.strip() or (_host(home) if home else "")
    if home:
        out.append(f'<p class="home"><a href="{escape(home)}">{escape(home_label)} →</a></p>')

    shown = listed(links)
    if shown:
        out.append("<h2>Short links</h2>")
        out.append("<ul>")
        for link in shown:
            out.append(
                f'<li><a href="{escape(cfg.short_url(link.slug))}">'
                f'<span class="short">{escape(site)}/<b>{escape(link.slug)}</b></span>'
                f'<span class="dest">→ {escape(_host(link.target))}</span>'
                + (f'<span class="comment">{escape(link.comment)}</span>' if link.comment else "")
                + "</a></li>"
            )
        out.append("</ul>")
    out.append("</main>")

    foot = []
    if home:
        foot.append(f'<a href="{escape(home)}">{escape(home_label)}</a>')
    contact = contact_href(p.contact)
    if contact:
        foot.append(f'<a href="{escape(contact)}">Contact</a>')
    if p.source_link:
        foot.append(f'Made with htlinks: <a href="{SOURCE_URL}">source on GitHub</a>')
    if foot:
        out.append("<footer>" + "".join(f"<span>{item}</span>" for item in foot) + "</footer>")
    out += ["</body>", "</html>"]
    return "\n".join(out) + "\n"
