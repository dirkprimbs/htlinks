"""Several domains serving the same .htaccess: base URL plus aliases."""

import gzip
import tempfile
import unittest
from pathlib import Path

from htlinks import logstats, page
from htlinks.config import Config, normalize_base_url, parse_aliases
from htlinks.htaccess import Link, skeleton


def cfg_with_alias(**kw) -> Config:
    cfg = Config(base_url="https://have-a-look.at/", aliases=["302co.de", "https://www.302co.de",
                                                              "https://HAVE-a-look.at"], **kw)
    return cfg


class ConfigTests(unittest.TestCase):
    def test_base_urls_are_normalised_and_deduplicated(self):
        cfg = cfg_with_alias()
        self.assertEqual(cfg.base_urls, ["https://have-a-look.at/", "https://302co.de/",
                                         "https://www.302co.de/"])
        self.assertEqual(cfg.hosts, ["have-a-look.at", "302co.de", "www.302co.de"])

    def test_short_url_defaults_to_base_and_can_pick_an_alias(self):
        cfg = Config(base_url="https://have-a-look.at", aliases=["302co.de"])
        self.assertEqual(cfg.short_url("x"), "https://have-a-look.at/x")
        self.assertEqual(cfg.short_url("x", "302co.de"), "https://302co.de/x")
        self.assertEqual(cfg.short_url("x", "unknown.example"), "https://have-a-look.at/x")
        self.assertEqual(cfg.short_urls("x"), ["https://have-a-look.at/x", "https://302co.de/x"])

    def test_no_aliases_behaves_as_before(self):
        cfg = Config(base_url="https://sho.rt/")
        self.assertEqual(cfg.hosts, ["sho.rt"])
        self.assertEqual(cfg.log_pattern, "*sho[._]rt*")
        self.assertEqual(cfg.short_urls("a"), ["https://sho.rt/a"])

    def test_log_patterns_cover_every_domain_unless_set(self):
        cfg = Config(base_url="https://have-a-look.at/", aliases=["302co.de"])
        self.assertEqual(cfg.log_patterns, ["*have-a-look[._]at*", "*302co[._]de*"])
        cfg.logs.pattern = "a*, b*"
        self.assertEqual(cfg.log_patterns, ["a*", "b*"])

    def test_aliases_survive_a_round_trip(self):
        cfg = Config(base_url="https://have-a-look.at/", aliases=["https://302co.de/"])
        self.assertEqual(Config.from_dict(cfg.to_dict()).aliases, ["https://302co.de/"])
        self.assertEqual(Config.from_dict({"base_url": "https://x.y/"}).aliases, [])

    def test_at_most_three_aliases_count(self):
        cfg = Config(base_url="https://a.de/", aliases=["b.de", "c.de", "d.de", "e.de"])
        self.assertEqual(cfg.hosts, ["a.de", "b.de", "c.de", "d.de"])

    def test_helpers(self):
        self.assertEqual(normalize_base_url("302co.de"), "https://302co.de/")
        self.assertEqual(normalize_base_url("ftp://x"), "")
        self.assertEqual(parse_aliases(" a.de, b.de\nc.de "), ["a.de", "b.de", "c.de"])


LINE = ('1.2.3.4 - - [30/Nov/2026:10:00:00 +0100] "GET /{slug} HTTP/1.1" 302 0 '
        '"-" "Mozilla/5.0 (X11; Linux x86_64)"\n')


class LogTests(unittest.TestCase):
    def test_files_for_every_domain_and_clicks_per_domain(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "access_log_have-a-look_at_2026-11-30").write_text(LINE.format(slug="talk") * 2)
            with gzip.open(root / "access_log_302co_de_2026-11-30.gz", "wt") as fh:
                fh.write(LINE.format(slug="talk"))
            (root / "access_log_other_de_2026-11-30").write_text(LINE.format(slug="talk"))
            cfg = Config(base_url="https://have-a-look.at/", aliases=["302co.de"])
            files = logstats.log_files(root, cfg.log_patterns)
            self.assertEqual(len(files), 2)
            hosts = logstats.files_by_host(root, cfg.hosts)
            report = logstats.collect(files, ["talk"], hosts=hosts)
            st = report.stats["talk"]
            self.assertEqual(st.clicks, 3)
            self.assertEqual(st.by_host, {"have-a-look.at": 2, "302co.de": 1})

    def test_single_pattern_still_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.log").write_text("")
            self.assertEqual(len(logstats.log_files(tmp, "*.log")), 1)


class PageTests(unittest.TestCase):
    def render(self, cfg):
        cfg.page.enabled = True
        cfg.page.nav_links = [{"label": "Links", "url": "https://302co.de/"}]
        return page.render(cfg, [Link("talk", "https://example.org/t", listed=True, comment="x")])

    def test_alias_page_marks_hosts_for_the_visitor_domain(self):
        html = self.render(Config(base_url="https://have-a-look.at/", aliases=["302co.de"]))
        self.assertIn('<body data-hosts="have-a-look.at 302co.de" data-base="https://have-a-look.at/">', html)
        self.assertIn('<span class="site-host">have-a-look.at</span>/<b>talk</b>', html)
        self.assertIn('Also at <span class="alt-hosts"><a href="https://302co.de/" '
                      'title="Show the links on 302co.de">302co.de</a></span>', html)
        # The nav entry for an alias counts as the current site.
        self.assertIn('href="https://302co.de/" aria-current="page"', html)
        self.assertIn('data-copy-url="https://have-a-look.at/talk"', html)

    def test_single_domain_page_has_no_alias_markup(self):
        html = self.render(Config(base_url="https://have-a-look.at/"))
        self.assertIn("<body>", html)
        self.assertNotIn("site-host\">", html)
        self.assertNotIn("Also at", html)


class SkeletonTests(unittest.TestCase):
    def test_alias_skeleton_keeps_each_domain(self):
        text = skeleton("https://have-a-look.at/", ["https://302co.de/"])
        self.assertIn("# .htaccess for have-a-look.at and 302co.de", text)
        self.assertIn(r"# RewriteCond %{HTTP_HOST} ^(www\.)?(have-a-look\.at|302co\.de)$ [NC]", text)
        self.assertIn("# RewriteRule ^ https://%2%{REQUEST_URI} [R=301,L]", text)
        self.assertNotIn("https://have-a-look.at%{REQUEST_URI}", text)

    def test_single_skeleton_unchanged(self):
        text = skeleton("https://sho.rt/")
        self.assertIn(r"# RewriteCond %{HTTP_HOST} !^sho\.rt$ [NC]", text)
        self.assertIn("# RewriteRule ^ https://sho.rt%{REQUEST_URI} [R=301,L]", text)


if __name__ == "__main__":
    unittest.main()
