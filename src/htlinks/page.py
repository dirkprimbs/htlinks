"""The start page: a self-contained index.html for the short-link domain.

Without it, the bare domain answers with "403 Forbidden" or an empty listing.
The page says whose links these are, offers a top navigation bar and light/dark
theme toggle, points home, offers a contact link, and lists the short links that
were marked as listed — each with its public comment and optional preview image.

It is one self-contained file with zero external requests (other than any
preview images assigned to listed links). The output depends only on the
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
    '<rect x="4" y="4" width="56" height="56" rx="14" fill="#0C7C74"/>'
    '<path d="M27 37l12-12M30 23h11v11" fill="none" stroke="#fff" stroke-width="4.5" '
    'stroke-linecap="round" stroke-linejoin="round"/>'
    '<path d="M33 41v2a4 4 0 0 1-4 4H21a4 4 0 0 1-4-4v-8a4 4 0 0 1 4-4h2" fill="none" stroke="#fff" '
    'stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round" opacity=".75"/></svg>'
)

_ICON_EXTERNAL = (
    '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M7 17 17 7"/><path d="M7 7h10v10"/></svg>'
)

_ICON_COPY = (
    '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"/>'
    '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>'
)

_THEME_PREPAINT = """\
(function () {
  var mode = 'auto';
  try {
    var saved = localStorage.getItem('theme');
    if (saved === 'light' || saved === 'dark') mode = saved;
  } catch (e) {}
  var dark = mode === 'dark' || (mode === 'auto' && window.matchMedia('(prefers-color-scheme: dark)').matches);
  var root = document.documentElement;
  root.setAttribute('data-theme-mode', mode);
  if (dark) root.setAttribute('data-theme', 'dark');
})();"""

_SCRIPT = """\
(function () {
  var btn = document.querySelector('.theme-toggle');
  if (btn) {
    var root = document.documentElement;
    var mq = window.matchMedia('(prefers-color-scheme: dark)');
    var nextMode = { auto: 'light', light: 'dark', dark: 'auto' };
    var labels = {
      auto: 'Theme: follow system. Click for light.',
      light: 'Theme: light. Click for dark.',
      dark: 'Theme: dark. Click to follow system.'
    };
    function apply(mode) {
      var dark = mode === 'dark' || (mode === 'auto' && mq.matches);
      root.setAttribute('data-theme-mode', mode);
      if (dark) root.setAttribute('data-theme', 'dark');
      else root.removeAttribute('data-theme');
      btn.setAttribute('aria-label', labels[mode]);
      btn.setAttribute('title', labels[mode]);
    }
    apply(root.getAttribute('data-theme-mode') || 'auto');
    btn.addEventListener('click', function () {
      var cur = root.getAttribute('data-theme-mode') || 'auto';
      var nxt = nextMode[cur] || 'auto';
      try {
        if (nxt === 'auto') localStorage.removeItem('theme');
        else localStorage.setItem('theme', nxt);
      } catch (e) {}
      apply(nxt);
    });
    mq.addEventListener('change', function () {
      if ((root.getAttribute('data-theme-mode') || 'auto') === 'auto') apply('auto');
    });
  }
  // The same file is served on every domain of the site (base URL and
  // aliases). Show the short links on the domain the visitor came in on.
  var hostsAttr = document.body.getAttribute('data-hosts');
  if (hostsAttr) {
    var hosts = hostsAttr.split(' ');
    var primary = hosts[0];
    var here = location.hostname.toLowerCase().replace(/^www\\./, '');
    if (here !== primary && hosts.indexOf(here) >= 0) {
      var from = document.body.getAttribute('data-base') || ('https://' + primary + '/');
      var to = location.protocol + '//' + here + '/';
      document.querySelectorAll('[href], [data-copy-url], [aria-label]').forEach(function (el) {
        ['href', 'data-copy-url', 'aria-label'].forEach(function (name) {
          var v = el.getAttribute(name);
          if (v && v.indexOf(from) >= 0) el.setAttribute(name, v.split(from).join(to));
        });
      });
      document.querySelectorAll('.site-host').forEach(function (el) { el.textContent = here; });
      if (document.title === primary) document.title = here;
      var alt = document.querySelector('.alt-hosts');
      if (alt) {
        // Links to the start page on each other domain, so visitors can pick
        // which address the copy buttons hand out.
        alt.textContent = '';
        hosts.filter(function (h) { return h !== here; }).forEach(function (h, i) {
          if (i) alt.appendChild(document.createTextNode(', '));
          var a = document.createElement('a');
          a.href = location.protocol + '//' + h + '/';
          a.textContent = h;
          a.title = 'Show the links on ' + h;
          alt.appendChild(a);
        });
      }
    }
  }
  document.addEventListener('click', function (e) {
    var copy = e.target.closest('[data-copy-url]');
    if (!copy) return;
    var url = copy.getAttribute('data-copy-url') || '';
    if (!url || !navigator.clipboard || !navigator.clipboard.writeText) return;
    var span = copy.querySelector('span');
    navigator.clipboard.writeText(url).then(function () {
      if (span) {
        span.textContent = 'Copied!';
        setTimeout(function () { span.textContent = 'Copy'; }, 1600);
      }
    });
  });
})();"""

_CSS = """\
:root {
  color-scheme: light;
  --text-main: #242424; --text-muted: #666666; --text-faint: #8A8A8A;
  --accent: #0C7C74; --accent-hover: #09665F; --accent-soft: rgba(12, 124, 116, 0.10); --accent-fg: #FFFFFF;
  --bg: #FFFFFF; --header-bg: rgba(255, 255, 255, 0.92);
  --surface: #FAFAFA; --surface-strong: #F2F2F2;
  --border: #E9E9E9; --border-strong: #D6D6D6;
  --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.04); --shadow-md: 0 10px 28px rgba(0, 0, 0, 0.07);
  --radius: 14px;
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --text-main: #E8E8E8; --text-muted: #A0A0A0; --text-faint: #787878;
  --accent: #44A49C; --accent-hover: #58B8B0; --accent-soft: rgba(68, 164, 156, 0.14); --accent-fg: #141414;
  --bg: #181818; --header-bg: rgba(24, 24, 24, 0.92);
  --surface: #212121; --surface-strong: #2A2A2A;
  --border: #2F2F2F; --border-strong: #424242;
  --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.25); --shadow-md: 0 12px 32px rgba(0, 0, 0, 0.42);
}
*, *::before, *::after { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0; min-height: 100vh; display: flex; flex-direction: column;
  background: var(--bg); color: var(--text-main);
  font: 16px/1.55 "Plus Jakarta Sans", system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  -webkit-font-smoothing: antialiased;
}
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
a:focus-visible, button:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 6px; }

.topbar {
  position: sticky; top: 0; z-index: 50;
  background: var(--header-bg); backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px);
  border-bottom: 1px solid var(--border);
}
.topbar-inner {
  max-width: 1080px; margin: 0 auto; padding: 12px 24px;
  display: flex; align-items: center; justify-content: space-between; gap: 16px;
}
.brand {
  font-weight: 700; font-size: 15px; color: var(--text-main); letter-spacing: -0.01em;
  display: inline-flex; align-items: center; gap: 8px; white-space: nowrap;
}
.brand:hover { color: var(--accent); text-decoration: none; }
.brand-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--accent); flex-shrink: 0; }
.nav-right { display: flex; align-items: center; gap: 6px; }
.nav-links { display: flex; align-items: center; gap: 4px; flex-wrap: wrap; }
.nav-links a {
  display: inline-block; padding: 5px 10px; border-radius: 8px;
  font-size: 14px; color: var(--text-muted); transition: background 140ms ease, color 140ms ease;
}
.nav-links a:hover { color: var(--text-main); background: var(--surface-strong); text-decoration: none; }
.nav-links a[aria-current="page"] { color: var(--accent); background: var(--accent-soft); font-weight: 700; }

.theme-toggle {
  appearance: none; border: 1px solid var(--border); background: var(--surface); color: var(--text-muted);
  width: 34px; height: 34px; border-radius: 8px;
  display: inline-flex; align-items: center; justify-content: center; cursor: pointer;
  margin-left: 6px; flex-shrink: 0; transition: border-color 140ms ease, color 140ms ease, background 140ms ease;
}
.theme-toggle:hover { color: var(--text-main); border-color: var(--border-strong); background: var(--surface-strong); }
.theme-toggle svg { display: none; }
:root[data-theme-mode="auto"] .theme-toggle .icon-auto,
:root[data-theme-mode="light"] .theme-toggle .icon-sun,
:root[data-theme-mode="dark"] .theme-toggle .icon-moon { display: block; }

.masthead {
  background: radial-gradient(900px 260px at 12% -10%, var(--accent-soft), transparent 70%), var(--surface);
  border-bottom: 1px solid var(--border);
}
.masthead-inner {
  max-width: 1080px; margin: 0 auto; padding: 44px 24px 36px;
  display: flex; align-items: flex-end; justify-content: space-between; gap: 24px; flex-wrap: wrap;
}
.masthead-copy { max-width: 660px; }
.eyebrow {
  font-size: 12px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase;
  color: var(--accent); margin: 0 0 10px;
}
h1 {
  margin: 0 0 12px; font-size: clamp(30px, 4.5vw, 42px);
  line-height: 1.12; letter-spacing: -0.025em; overflow-wrap: anywhere;
}
.intro { margin: 0; font-size: 17px; color: var(--text-muted); line-height: 1.55; }
.masthead-meta { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.stat-pill {
  display: inline-flex; align-items: center; gap: 0.3em; padding: 6px 12px; border-radius: 999px;
  background: var(--bg); border: 1px solid var(--border); font-size: 13px; font-weight: 700; color: var(--text-main);
}
.home-pill {
  display: inline-flex; align-items: center; gap: 6px; padding: 8px 14px; border-radius: 10px;
  background: var(--bg); border: 1px solid var(--border); font-size: 14px; font-weight: 700; color: var(--text-main);
  transition: border-color 140ms ease, color 140ms ease;
}
.home-pill:hover { border-color: var(--accent); color: var(--accent); text-decoration: none; }

main { flex: 1; width: 100%; max-width: 1080px; margin: 0 auto; padding: 36px 24px 56px; }
h2.section-heading {
  display: flex; align-items: center; gap: 14px;
  margin: 0 0 18px; font-size: 12px; font-weight: 700; letter-spacing: 0.1em;
  text-transform: uppercase; color: var(--text-faint);
}
h2.section-heading::after { content: ""; flex: 1; height: 1px; background: var(--border); }

ul.links-grid {
  list-style: none; margin: 0; padding: 0;
  display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 22px;
}
li.link-card {
  display: flex; flex-direction: column;
  background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
  overflow: hidden; box-shadow: var(--shadow-sm);
  transition: transform 180ms ease, border-color 180ms ease, box-shadow 180ms ease;
}
li.link-card:hover { transform: translateY(-2px); border-color: var(--border-strong); box-shadow: var(--shadow-md); }

.card-media {
  position: relative; display: block; aspect-ratio: 16 / 10;
  overflow: hidden; background: var(--surface-strong); border-bottom: 1px solid var(--border);
}
.card-media img {
  width: 100%; height: 100%; object-fit: cover; display: block;
  transition: transform 320ms ease;
}
li.link-card:hover .card-media img { transform: scale(1.03); }

.card-body { padding: 18px 20px 16px; display: flex; flex-direction: column; gap: 8px; flex: 1; }
.card-meta { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.short {
  font-family: ui-monospace, "SF Mono", "Cascadia Mono", Menlo, Consolas, monospace;
  font-size: 14px; color: var(--text-muted); overflow-wrap: anywhere;
}
.short a { color: inherit; text-decoration: none; }
.short a:hover { text-decoration: none; }
.short b { font-weight: 700; color: var(--accent); }
.dest { font-size: 13px; color: var(--text-faint); white-space: nowrap; }
.comment { margin: 0; font-size: 16px; color: var(--text-main); line-height: 1.45; }

.card-actions {
  padding: 12px 20px 16px; border-top: 1px solid var(--border);
  display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
}
.btn-primary {
  display: inline-flex; align-items: center; gap: 6px; padding: 7px 13px; border-radius: 9px;
  background: var(--accent); color: var(--accent-fg); font-size: 13px; font-weight: 700;
  text-decoration: none; transition: background 140ms ease;
}
.btn-primary:hover { background: var(--accent-hover); text-decoration: none; }
.action-chip {
  appearance: none; display: inline-flex; align-items: center; gap: 6px; padding: 6px 10px;
  border-radius: 8px; border: 1px solid var(--border); background: var(--bg); color: var(--text-muted);
  font-family: inherit; font-size: 13px; font-weight: 700; cursor: pointer;
  transition: border-color 140ms ease, color 140ms ease, background 140ms ease;
}
.action-chip:hover { color: var(--text-main); border-color: var(--border-strong); background: var(--surface-strong); }

footer {
  width: 100%; max-width: 1080px; margin: 0 auto; padding: 24px 24px 44px;
  border-top: 1px solid var(--border); font-size: 14px; color: var(--text-muted);
  display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap;
}
footer a { color: var(--accent); text-decoration: none; }
footer a:hover { text-decoration: underline; }
.footer-items { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }

@media (max-width: 780px) {
  ul.links-grid { grid-template-columns: 1fr; }
  .masthead-inner { padding: 32px 20px 28px; }
  main { padding: 24px 20px 44px; }
  .topbar-inner { padding: 10px 16px; }
  .nav-links a { padding: 5px 8px; font-size: 13px; }
}
@media (prefers-reduced-motion: reduce) {
  li.link-card, .card-media img { transition: none; }
  li.link-card:hover { transform: none; }
  li.link-card:hover .card-media img { transform: none; }
}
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


def image_href(value: str) -> str | None:
    """Validate an image URL: absolute http(s) or root-relative /path."""
    value = value.strip()
    if not value:
        return None
    if value.startswith("/") and not value.startswith("//"):
        return value
    parts = urlsplit(value)
    return value if parts.scheme in ("http", "https") and parts.netloc else None


def _nav_href(value: str) -> str | None:
    value = value.strip()
    if not value:
        return None
    if value == "/" or (value.startswith("/") and not value.startswith("//")):
        return value
    return home_href(value)


def _host(url: str) -> str:
    host = urlsplit(url).hostname or ""
    return host[4:] if host.startswith("www.") else host


def listed(links: list[Link]) -> list[Link]:
    return [l for l in links if l.listed]


def _render_nav_links(cfg: Config, home: str | None, home_label: str, contact: str | None) -> str:
    p = cfg.page
    items: list[str] = []
    if p.nav_links:
        for entry in p.nav_links:
            if not isinstance(entry, dict):
                continue
            label = str(entry.get("label", "")).strip()
            href = _nav_href(str(entry.get("url", "")))
            if not label or not href:
                continue
            is_current = bool(entry.get("current")) or href == "/" or (
                _host(href).lower() in cfg.hosts
            )
            attrs = ' aria-current="page"' if is_current else ""
            if entry.get("external"):
                attrs += ' target="_blank" rel="noopener"'
            items.append(f'<a href="{escape(href)}"{attrs}>{escape(label)}</a>')
    else:
        if home:
            items.append(f'<a href="{escape(home)}">{escape(home_label)}</a>')
        if contact:
            items.append(f'<a href="{escape(contact)}">Contact</a>')
    if not items:
        return ""
    return '<nav aria-label="Sites"><div class="nav-links">' + "".join(items) + "</div></nav>"


def _site_host(cfg: Config) -> str:
    """The host name as shown on the page; marked for the domain swap when the
    site has aliases."""
    if len(cfg.hosts) < 2:
        return escape(cfg.host)
    return f'<span class="site-host">{escape(cfg.host)}</span>'


def _body_tag(cfg: Config) -> str:
    """<body>, carrying the site's domains when there is more than one, for the
    script that shows the links on the domain the visitor used."""
    if len(cfg.hosts) < 2:
        return "<body>"
    return (f'<body data-hosts="{escape(" ".join(cfg.hosts))}" '
            f'data-base="{escape(cfg.base_urls[0])}">')


def render(cfg: Config, links: list[Link]) -> str:
    p = cfg.page
    site = cfg.host
    title = p.title.strip() or site
    home = home_href(p.home_url)
    home_label = p.home_label.strip() or (_host(home) if home else "")
    contact = contact_href(p.contact)
    brand_label = p.brand.strip() or home_label or site or title
    brand_href = home or "/"

    nav_html = _render_nav_links(cfg, home, home_label, contact)
    shown = listed(links)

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
        f"<script>\n{_THEME_PREPAINT}\n</script>",
        "</head>",
        _body_tag(cfg),
        '<header class="topbar">',
        '  <div class="topbar-inner">',
        f'    <a class="brand" href="{escape(brand_href)}"><span class="brand-dot" aria-hidden="true"></span>{escape(brand_label)}</a>',
        '    <div class="nav-right">',
        f"      {nav_html}" if nav_html else "",
        '      <button type="button" class="theme-toggle" aria-label="Theme: follow system. Click for light." title="Theme: follow system. Click for light.">',
        '        <svg class="icon-auto" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="3" width="20" height="14" rx="2" ry="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/></svg>',
        '        <svg class="icon-moon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>',
        '        <svg class="icon-sun" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>',
        "      </button>",
        "    </div>",
        "  </div>",
        "</header>",
        '<section class="masthead">',
        '  <div class="masthead-inner">',
        '    <div class="masthead-copy">',
    ]
    if site:
        out.append(f'      <p class="eyebrow">{_site_host(cfg)}</p>')
    out.append(f"      <h1>{_site_host(cfg) if title == site else escape(title)}</h1>")
    if p.intro.strip():
        out.append(f'      <p class="intro">{escape(p.intro.strip())}</p>')
    out.append("    </div>")

    meta_items: list[str] = []
    if shown:
        count_label = f"{len(shown)} short link" + ("" if len(shown) == 1 else "s")
        meta_items.append(f'<span class="stat-pill">{escape(count_label)}</span>')
    if len(cfg.hosts) > 1:
        # The pill is a flex box, which drops the space before the inner span; the
        # gap in .stat-pill keeps the words apart.
        # Each other domain links to the start page there, whose copy buttons
        # then hand out that domain's short URLs.
        alt_links = ", ".join(
            f'<a href="{escape(url)}" title="Show the links on {escape(host)}">{escape(host)}</a>'
            for host, url in zip(cfg.hosts[1:], cfg.base_urls[1:])
        )
        meta_items.append(f'<span class="stat-pill">Also at <span class="alt-hosts">{alt_links}</span></span>')
    if home and not p.nav_links:
        meta_items.append(f'<a class="home-pill" href="{escape(home)}">{escape(home_label)} {_ICON_EXTERNAL}</a>')
    if meta_items:
        out.append('    <div class="masthead-meta">' + "".join(meta_items) + "</div>")

    out += [
        "  </div>",
        "</section>",
        "<main>",
    ]

    if shown:
        out.append('  <h2 class="section-heading">Short links</h2>')
        out.append('  <ul class="links-grid">')
        for link in shown:
            short_href = cfg.short_url(link.slug)
            img = image_href(link.image)
            alt = link.comment or f"{site}/{link.slug}"
            card = ['    <li class="link-card">']
            if img:
                card.append(
                    f'      <a class="card-media" href="{escape(short_href)}" tabindex="-1" aria-hidden="true">'
                    f'<img src="{escape(img)}" alt="{escape(alt)}" loading="lazy" decoding="async"></a>'
                )
            card.append('      <div class="card-body">')
            card.append(
                '        <div class="card-meta">'
                f'<span class="short"><a href="{escape(short_href)}">{_site_host(cfg)}/<b>{escape(link.slug)}</b></a></span>'
                f'<span class="dest">→ {escape(_host(link.target))}</span>'
                "</div>"
            )
            if link.comment:
                card.append(f'        <p class="comment">{escape(link.comment)}</p>')
            card.append("      </div>")
            card.append(
                '      <div class="card-actions">'
                f'<a class="btn-primary" href="{escape(short_href)}">Open link {_ICON_EXTERNAL}</a>'
                f'<button type="button" class="action-chip" data-copy-url="{escape(short_href)}" '
                f'aria-label="Copy {escape(short_href)}">{_ICON_COPY}<span>Copy</span></button>'
                "</div>"
            )
            card.append("    </li>")
            out.extend(card)
        out.append("  </ul>")
    out.append("</main>")

    foot_left = []
    foot_right = []
    if p.source_link:
        foot_left.append(f'Made with htlinks: <a href="{SOURCE_URL}">source on GitHub</a>')
    if home:
        foot_right.append(f'<a href="{escape(home)}">{escape(home_label)}</a>')
    if contact:
        foot_right.append(f'<a href="{escape(contact)}">Contact</a>')
    if foot_left or foot_right:
        out.append("<footer>")
        if foot_left:
            out.append('  <div class="footer-items">' + "".join(f"<span>{item}</span>" for item in foot_left) + "</div>")
        if foot_right:
            out.append('  <div class="footer-items">' + "".join(f"<span>{item}</span>" for item in foot_right) + "</div>")
        out.append("</footer>")

    out += [
        f"<script>\n{_SCRIPT}\n</script>",
        "</body>",
        "</html>",
    ]
    return "\n".join(line for line in out if line != "") + "\n"
