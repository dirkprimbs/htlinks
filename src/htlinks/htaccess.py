"""Read and write short links inside an Apache .htaccess file.

htlinks owns exactly one region of the file, between two marker comments:

    # BEGIN htlinks ...
    RewriteRule ^slug/?$ https://target [R=302,NE,QSD,NC,L]
    # END htlinks

Inside the block, a comment line above a rule belongs to that rule: "# text"
is a private note, "#+ text" lists the link on the start page with that text
as its public comment (see page.py).

Everything outside that region is kept byte for byte, so hand-written rules,
headers and comments survive every edit. Redirect rules that already exist
outside the region can be adopted into it (see Document.adoptable()).
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass, field
from urllib.parse import quote, urlsplit

BEGIN = "# BEGIN htlinks"
END = "# END htlinks"
BEGIN_LINE = BEGIN + " -- managed by htlinks; edits inside this block are overwritten"
LISTED = "#+"  # comment prefix: this link is shown on the start page
IMAGE = "#@"   # comment prefix: preview image URL for a listed link

CODES = (301, 302, 303, 307, 308)
CODE_HELP = {
    301: "permanent (cached by browsers, cannot be taken back)",
    302: "temporary (the usual choice)",
    303: "see other",
    307: "temporary, keeps the request method",
    308: "permanent, keeps the request method",
}

_SEGMENT = r"[A-Za-z0-9_~-][A-Za-z0-9._~-]*"
SLUG_RE = re.compile(rf"^{_SEGMENT}(?:/{_SEGMENT})*$")
SLUG_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i

# Characters left alone when percent-encoding a target: everything that is
# legal and meaningful in a URL. Spaces, quotes, backslashes and non-ASCII
# get encoded.
_URL_SAFE = ":/?#[]@!$&'()*+,;=%~-._"

_RULE_RE = re.compile(
    r"""^\s*RewriteRule\s+
        "?\^(?P<pattern>(?:[A-Za-z0-9_~/-]|\\\.)+?)(?P<slash>/\?)?\$"?\s+
        "?(?P<target>https?://[^\s"]+)"?\s+
        \[(?P<flags>[^\]]*)\]\s*$""",
    re.IGNORECASE | re.VERBOSE,
)


class LinkError(ValueError):
    pass


@dataclass
class Link:
    slug: str
    target: str
    code: int = 302
    forward_query: bool = False
    note: str = ""
    # Shown on the start page (index.html), with comment as its public text
    # and optional preview image URL (http(s)://... or root-relative /...).
    listed: bool = False
    comment: str = ""
    image: str = ""

    @property
    def key(self) -> str:
        return self.slug.lower()

    def pattern(self) -> str:
        return "^" + self.slug.replace(".", r"\.") + "/?$"

    def flags(self) -> str:
        # NE  emit the target as is; without it a "#" would become %23.
        # QSD drop the visitor's query string / QSA append it to the target.
        # NC  match the slug case-insensitively.
        qs = "QSA" if self.forward_query else "QSD"
        return f"[R={self.code},NE,{qs},NC,L]"

    def rule(self, pad: int = 0) -> str:
        return f"RewriteRule {self.pattern().ljust(pad)} {escape_target(self.target)} {self.flags()}"


def normalize_target(url: str) -> str:
    url = url.strip()
    return quote(url, safe=_URL_SAFE)


def escape_target(url: str) -> str:
    # In a substitution, $N and %N are back-references and %{...} is a
    # variable. A literal %20 would otherwise turn into "%2" + "0".
    return url.replace("\\", "%5C").replace("%", r"\%").replace("$", r"\$")


def unescape_target(raw: str) -> str:
    return re.sub(r"\\(.)", r"\1", raw)


def validate(link: Link) -> Link:
    """Return a cleaned copy of link, or raise LinkError."""
    slug = link.slug.strip().strip("/")
    if not slug:
        raise LinkError("The short name is empty.")
    if not SLUG_RE.match(slug):
        raise LinkError(
            f"'{slug}' is not a valid short name. Use letters, digits and . _ ~ - "
            "(a slash separates path parts; no part may start with a dot)."
        )
    target = normalize_target(link.target)
    parts = urlsplit(target)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise LinkError(f"'{link.target}' is not an absolute http(s) URL.")
    code = int(link.code)
    if code not in CODES:
        raise LinkError(f"Redirect code must be one of {', '.join(map(str, CODES))}.")
    note = " ".join(link.note.split())
    listed = bool(link.listed)
    comment = " ".join(link.comment.split()) if listed else ""
    image = link.image.strip() if listed else ""
    if image:
        img_parts = urlsplit(image)
        is_rel = image.startswith("/") and not image.startswith("//")
        is_http = img_parts.scheme in ("http", "https") and bool(img_parts.netloc)
        if not (is_rel or is_http):
            raise LinkError(f"'{link.image}' is not a valid image URL (use https://... or /path/...).")
    return Link(slug, target, code, bool(link.forward_query), note, listed, comment, image)


def random_slug(taken: set[str], length: int = 5) -> str:
    while True:
        slug = "".join(secrets.choice(SLUG_ALPHABET) for _ in range(length))
        if slug not in taken:
            return slug


def parse_rule(line: str) -> Link | None:
    """Recognise a plain redirect rule; None if the line is anything else."""
    m = _RULE_RE.match(line)
    if not m:
        return None
    flags = [f.strip().upper() for f in m["flags"].split(",")]
    code = None
    for f in flags:
        if f == "R":
            code = 302
        elif f.startswith("R="):
            try:
                code = int(f[2:])
            except ValueError:
                return None
    if code not in CODES or "L" not in flags:
        return None
    target = unescape_target(m["target"])
    if "QSA" in flags:
        forward = True
    elif "QSD" in flags:
        forward = False
    else:
        # Apache's default: pass the query on unless the target has its own.
        forward = "?" not in target
    slug = m["pattern"].replace(r"\.", ".")
    if not SLUG_RE.match(slug):
        return None
    return Link(slug, target, code, forward)


@dataclass
class Document:
    """An .htaccess file split into: lines before the block, links, lines after."""

    before: list[str] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    after: list[str] = field(default_factory=list)
    has_block: bool = False
    newline: str = "\n"

    # -- parsing / rendering -------------------------------------------------
    @classmethod
    def parse(cls, text: str) -> "Document":
        newline = "\r\n" if "\r\n" in text else "\n"
        lines = text.splitlines()
        start = next((i for i, l in enumerate(lines) if l.strip().startswith(BEGIN)), None)
        if start is None:
            return cls(before=lines, newline=newline)
        end = next((i for i in range(start + 1, len(lines)) if lines[i].strip().startswith(END)), None)
        if end is None:
            raise LinkError(f"Found '{BEGIN}' but no matching '{END}' line.")
        doc = cls(before=lines[:start], after=lines[end + 1:], has_block=True, newline=newline)
        note, listed, comment, image = "", False, "", ""
        for raw in lines[start + 1:end]:
            line = raw.strip()
            if not line:
                continue
            if line.startswith(LISTED):
                listed, comment = True, line[len(LISTED):].strip()
                continue
            if line.startswith(IMAGE):
                image = line[len(IMAGE):].strip()
                continue
            if line.startswith("#"):
                note = line.lstrip("#").strip()
                continue
            link = parse_rule(line)
            if link is None:
                raise LinkError(f"Unrecognised line inside the htlinks block: {line}")
            link.note, link.listed, link.comment, link.image = note, listed, comment, (image if listed else "")
            note, listed, comment, image = "", False, "", ""
            doc.links.append(link)
        return doc

    def render(self) -> str:
        out = list(self.before)
        if self.has_block:
            out.append(BEGIN_LINE)
            pad = max((len(l.pattern()) for l in self.links), default=0)
            for link in self.links:
                if link.note:
                    out.append(f"# {link.note}")
                if link.listed:
                    out.append(f"{LISTED} {link.comment}".rstrip())
                    if link.image:
                        out.append(f"{IMAGE} {link.image}")
                out.append(link.rule(pad))
            out.append(END)
        out.extend(self.after)
        return self.newline.join(out) + self.newline

    # -- link operations -----------------------------------------------------
    def get(self, slug: str) -> Link | None:
        key = slug.strip("/").lower()
        return next((l for l in self.links if l.key == key), None)

    def add(self, link: Link) -> Link:
        link = validate(link)
        if self.get(link.slug):
            raise LinkError(f"'{link.slug}' already exists.")
        self.ensure_block()
        self.links.append(link)
        return link

    def update(self, slug: str, link: Link) -> Link:
        old = self.get(slug)
        if old is None:
            raise LinkError(f"No link named '{slug}'.")
        link = validate(link)
        clash = self.get(link.slug)
        if clash is not None and clash is not old:
            raise LinkError(f"'{link.slug}' already exists.")
        self.links[self.links.index(old)] = link
        return link

    def remove(self, slug: str) -> Link:
        old = self.get(slug)
        if old is None:
            raise LinkError(f"No link named '{slug}'.")
        self.links.remove(old)
        return old

    # -- structure -----------------------------------------------------------
    def ensure_block(self, at: int | None = None) -> None:
        """Create the managed block if missing.

        Default position: right after the first "RewriteEngine On". Slugs can
        never start with a dot, so this cannot shadow /.well-known/ guards.
        """
        if self.has_block:
            return
        if at is None:
            at = next(
                (i + 1 for i, l in enumerate(self.before)
                 if re.match(r"^\s*RewriteEngine\s+on\b", l, re.I)),
                None,
            )
        if at is None:
            if self.before and self.before[-1].strip():
                self.before.append("")
            self.before.append("RewriteEngine On")
            at = len(self.before)
        self.after = self.before[at:]
        self.before = self.before[:at]
        self.has_block = True

    def _take(self, lines: list[str], seen: set[str]) -> tuple[list[str], list[Link], int | None]:
        kept: list[str] = []
        moved: list[Link] = []
        first = None
        for i, line in enumerate(lines):
            link = parse_rule(line)
            if link is not None and link.key not in seen:
                # A rule guarded by RewriteCond is conditional; moving it
                # would change what it does. Leave those alone.
                prev = next((p.strip() for p in reversed(lines[:i]) if p.strip()), "")
                if not prev.lower().startswith("rewritecond"):
                    seen.add(link.key)
                    moved.append(link)
                    if first is None:
                        first = len(kept)
                    continue
            kept.append(line)
        return kept, moved, first

    def adoptable(self) -> list[Link]:
        """Plain redirect rules outside the block that htlinks could manage."""
        seen = {l.key for l in self.links}
        found = self._take(self.before, seen)[1]
        if self.has_block:
            found += self._take(self.after, seen)[1]
        return found

    def adopt(self) -> list[Link]:
        """Move adoptable rules into the block, where the first one stood."""
        seen = {l.key for l in self.links}
        if not self.has_block:
            kept, moved, first = self._take(self.before, seen)
            if not moved:
                return []
            self.before, self.after, self.has_block = kept[:first], kept[first:], True
        else:
            self.before, moved, _ = self._take(self.before, seen)
            self.after, more, _ = self._take(self.after, seen)
            moved += more
        self.links.extend(moved)
        return moved


def skeleton(base_url: str, aliases: list[str] | tuple[str, ...] = ()) -> str:
    """A minimal, working .htaccess for a domain that only does short links.

    With aliases (other domains pointed at the same folder), the optional
    canonical-host rule only forces HTTPS and keeps whichever domain was asked
    for: sending every alias to one host would stop the aliases working.
    """
    parts = urlsplit(base_url)
    host = parts.hostname or "example.com"
    others = [h for h in (urlsplit(a if "://" in a else "https://" + a).hostname for a in aliases)
              if h and h != host]
    names = [host, *others]
    host_re = "|".join(n.replace(".", r"\.") for n in names)
    if len(names) > 1:
        host_re = f"({host_re})"
    home = base_url if base_url.endswith("/") else base_url + "/"
    if others:
        canonical = f"""\
# Optional: force HTTPS. This file also serves {", ".join(others)}; each domain
# keeps its own name. Leave this off if your hosting panel already does it, and
# test once over plain http:// after enabling -- if TLS ends before Apache,
# %{{HTTPS}} is empty and this loops forever. Every domain needs a certificate.
# RewriteCond %{{HTTPS}} !=on
# RewriteCond %{{HTTP_HOST}} ^(www\\.)?{host_re}$ [NC]
# RewriteRule ^ https://%2%{{REQUEST_URI}} [R=301,L]"""
    else:
        canonical = f"""\
# Optional: force HTTPS and a single host name. Leave this off if your hosting
# panel already does it, and test once over plain http:// after enabling --
# if TLS ends before Apache, %{{HTTPS}} is empty and this loops forever.
# RewriteCond %{{HTTPS}} !=on [OR]
# RewriteCond %{{HTTP_HOST}} !^{host_re}$ [NC]
# RewriteRule ^ https://{host}%{{REQUEST_URI}} [R=301,L]"""
    return f"""\
# .htaccess for {" and ".join(names) if len(names) == 2 else ", ".join(names)}, maintained with htlinks.
# Lines outside the htlinks block are yours; htlinks leaves them alone.

Options -Indexes

<IfModule mod_headers.c>
    # Keep short links out of search engine indexes.
    Header always set X-Robots-Tag "noindex, nofollow"
</IfModule>

RewriteEngine On

# Never interfere with certificate validation (Let's Encrypt HTTP-01).
RewriteRule ^\\.well-known/ - [L]

# Refuse every other dotfile (.git, .env, editor leftovers ...).
RewriteRule (^|/)\\. - [F]

{BEGIN_LINE}
{END}

{canonical}

# Optional: send unknown short names somewhere instead of a 404.
# RewriteCond %{{REQUEST_FILENAME}} !-f
# RewriteCond %{{REQUEST_FILENAME}} !-d
# RewriteRule ^. {home} [R=302,L]
"""
