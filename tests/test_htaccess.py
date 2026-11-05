import unittest

from htlinks.htaccess import BEGIN, END, Document, Link, LinkError, parse_rule, skeleton, validate

EXISTING = """\
Options -Indexes
RewriteEngine On
RewriteRule ^\\.well-known/ - [L]

# my links
RewriteRule ^blog/?$  https://blog.example.org/ [R=302,NE,QSD,NC,L]
RewriteRule ^shop$ https://shop.example.org/?ref=short [R=301,L]

RewriteCond %{HTTP_HOST} ^old\\.example\\.com$
RewriteRule ^conditional/?$ https://example.org/ [R=302,L]
RewriteRule ^internal$ /index.html [L]
"""


class ParseRender(unittest.TestCase):
    def test_round_trip_without_block_is_identical(self):
        self.assertEqual(Document.parse(EXISTING).render(), EXISTING)

    def test_round_trip_with_block(self):
        doc = Document.parse(skeleton("https://example.com/"))
        doc.add(Link("a", "https://example.org/x", 307, True, "a note"))
        text = doc.render()
        again = Document.parse(text)
        self.assertEqual(again.render(), text)
        self.assertEqual(again.links, [Link("a", "https://example.org/x", 307, True, "a note")])

    def test_crlf_preserved(self):
        text = EXISTING.replace("\n", "\r\n")
        self.assertEqual(Document.parse(text).render(), text)

    def test_missing_end_marker(self):
        with self.assertRaises(LinkError):
            Document.parse(f"{BEGIN}\nRewriteRule ^a/?$ https://x.org [R=302,L]\n")

    def test_garbage_inside_block(self):
        with self.assertRaises(LinkError):
            Document.parse(f"{BEGIN}\nHeader set X y\n{END}\n")


class Adoption(unittest.TestCase):
    def test_adopts_only_plain_unconditional_redirects(self):
        doc = Document.parse(EXISTING)
        found = doc.adoptable()
        self.assertEqual([l.slug for l in found], ["blog", "shop"])
        self.assertEqual(found[1].code, 301)
        self.assertFalse(found[1].forward_query)  # target has its own query, no QSA

    def test_adopt_keeps_position_and_everything_else(self):
        doc = Document.parse(EXISTING)
        doc.adopt()
        text = doc.render()
        lines = text.splitlines()
        self.assertEqual(lines[4], "# my links")
        self.assertTrue(lines[5].startswith(BEGIN))
        self.assertIn("RewriteRule ^conditional/?$", text)
        self.assertIn("RewriteRule ^internal$ /index.html [L]", text)
        self.assertEqual(text.count("^blog/?$"), 1)
        self.assertEqual(Document.parse(text).adoptable(), [])

    def test_block_created_after_rewrite_engine(self):
        doc = Document.parse("Options -Indexes\nRewriteEngine on\nRewriteRule ^x - [F]\n")
        doc.add(Link("go", "https://example.org"))
        lines = doc.render().splitlines()
        self.assertEqual(lines[1], "RewriteEngine on")
        self.assertTrue(lines[2].startswith(BEGIN))

    def test_block_and_engine_appended_when_missing(self):
        doc = Document.parse("Options -Indexes\n")
        doc.add(Link("go", "https://example.org"))
        self.assertIn("RewriteEngine On\n" + BEGIN, doc.render())


class Validation(unittest.TestCase):
    def test_slug_rules(self):
        for bad in ["", ".hidden", "a/.b", "a b", "ä", "a?b"]:
            with self.assertRaises(LinkError, msg=bad):
                validate(Link(bad, "https://example.org"))
        for good in ["a", "A-b_c.d~e", "talks/2026"]:
            validate(Link(good, "https://example.org"))

    def test_target_rules(self):
        for bad in ["example.org", "ftp://example.org", "javascript:alert(1)", "https://"]:
            with self.assertRaises(LinkError, msg=bad):
                validate(Link("a", bad))

    def test_target_is_encoded(self):
        link = validate(Link("a", " https://example.org/a b/ü?q=\"x\" "))
        self.assertEqual(link.target, "https://example.org/a%20b/%C3%BC?q=%22x%22")

    def test_duplicates_are_case_insensitive(self):
        doc = Document.parse("")
        doc.add(Link("Go", "https://example.org"))
        with self.assertRaises(LinkError):
            doc.add(Link("go", "https://example.org"))

    def test_mod_rewrite_specials_are_escaped(self):
        link = Link("a", "https://example.org/a%20b?x=$1&y=%{HTTP_HOST}")
        rule = link.rule()
        self.assertIn(r"a\%20b?x=\$1&y=\%{HTTP_HOST}", rule)
        self.assertEqual(parse_rule(rule).target, link.target)


if __name__ == "__main__":
    unittest.main()
