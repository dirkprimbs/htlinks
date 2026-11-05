import gzip
import tempfile
import unittest
from pathlib import Path

from htlinks.config import default_log_pattern
from htlinks.logstats import collect, is_bot, log_files, parse_time

CHROME = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36"
LINES = [
    f'1.2.3.4 - - [04/Nov/2026:10:00:00 +0100] "GET /go HTTP/1.1" 302 200 "https://news.example/" "{CHROME}"',
    f'1.2.3.4 - - [04/Nov/2026:10:05:00 +0100] "GET /GO/?utm=x HTTP/1.1" 302 200 "-" "{CHROME}" "extra" "fields"',
    f'5.6.7.8 - - [05/Nov/2026:09:00:00 +0100] "GET /go HTTP/2.0" 302 200 "-" "{CHROME} Edg/130"',
    '9.9.9.9 - - [05/Nov/2026:09:00:01 +0100] "GET /go HTTP/1.1" 302 200 "-" "Mastodon/4.3 (+https://social.example/)"',
    '9.9.9.9 - - [05/Nov/2026:09:00:02 +0100] "HEAD /go HTTP/1.1" 302 0 "-" "curl/8.0"',
    f'1.2.3.4 - - [05/Nov/2026:11:00:00 +0100] "GET /missing HTTP/1.1" 404 200 "-" "{CHROME}"',
    f'1.2.3.4 - - [05/Nov/2026:11:00:00 +0100] "GET /other HTTP/1.1" 200 200 "-" "{CHROME}"',
    'not a log line',
]


class LogStats(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        with gzip.open(root / "access_log_example_com_2026-11-05.gz", "wt") as fh:
            fh.write("\n".join(LINES) + "\n")
        (root / "access_log_other_org_2026-11-05").write_text(LINES[0] + "\n")
        self.files = log_files(root, default_log_pattern("example.com"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_pattern_selects_site(self):
        self.assertEqual(len(self.files), 1)

    def test_counts(self):
        r = collect(self.files, ["go", "other"])
        go = r.stats["go"]
        self.assertEqual(go.clicks, 3)
        self.assertEqual(go.bots, 2)
        self.assertEqual(go.unique, 2)
        self.assertEqual(go.referrers["news.example"], 1)
        self.assertEqual(r.stats["other"].clicks, 0)  # 200, not a redirect
        self.assertEqual(r.not_found["missing"], 1)
        self.assertEqual(r.unparsed, 1)

    def test_bots_included_on_request(self):
        self.assertEqual(collect(self.files, ["go"], include_bots=True).stats["go"].clicks, 5)

    def test_helpers(self):
        self.assertEqual(parse_time("04/Nov/2026:10:00:00 -0230").utcoffset().total_seconds(), -9000)
        self.assertTrue(is_bot("Googlebot/2.1"))
        self.assertFalse(is_bot(CHROME))
        self.assertFalse(is_bot(None))


if __name__ == "__main__":
    unittest.main()
