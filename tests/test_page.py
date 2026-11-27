import tempfile
import unittest

from htlinks import page
from htlinks.config import Config
from htlinks.htaccess import Document, Link, validate
from htlinks.workspace import PageConflict, Workspace


class FakeServer:
    def __init__(self, data=None):
        self.data = data
        self.uploads = 0

    def download(self):
        return self.data

    def upload(self, data):
        self.data = data
        self.uploads += 1


class ListingTests(unittest.TestCase):
    def test_listing_round_trips_through_the_file(self):
        doc = Document.parse("RewriteEngine On\n")
        doc.add(Link("talk", "https://example.org/t", note="private", listed=True, comment="Slides  of my talk"))
        doc.add(Link("bare", "https://example.org/b", listed=True))
        doc.add(Link("plain", "https://example.org/p", note="just a note"))
        text = doc.render()
        self.assertIn("# private\n#+ Slides of my talk\nRewriteRule ^talk/?$", text)
        self.assertIn("\n#+\nRewriteRule ^bare/?$", text)
        again = Document.parse(text)
        self.assertEqual(again.links, doc.links)
        self.assertEqual(again.render(), text)
        self.assertEqual([l.slug for l in page.listed(again.links)], ["talk", "bare"])

    def test_comment_needs_listing(self):
        self.assertEqual(validate(Link("a", "https://example.org", comment="x")).comment, "")

    def test_image_round_trips_and_validates(self):
        doc = Document.parse("RewriteEngine On\n")
        doc.add(Link("talk", "https://example.org/t", listed=True, comment="My talk",
                     image="https://example.org/card.png"))
        doc.add(Link("rel", "https://example.org/r", listed=True, image="/previews/r.png"))
        text = doc.render()
        self.assertIn("#+ My talk\n#@ https://example.org/card.png\nRewriteRule ^talk/?$", text)
        self.assertIn("#+\n#@ /previews/r.png\nRewriteRule ^rel/?$", text)
        again = Document.parse(text)
        self.assertEqual(again.links, doc.links)
        self.assertEqual(validate(Link("a", "https://example.org", image="https://example.org/x.png")).image, "")
        from htlinks.htaccess import LinkError
        with self.assertRaises(LinkError):
            validate(Link("a", "https://example.org", listed=True, image="javascript:alert(1)"))

    def test_files_without_listings_are_unchanged(self):
        text = ("RewriteEngine On\n# BEGIN htlinks -- managed by htlinks; edits inside this block are overwritten\n"
                "# a note\nRewriteRule ^a/?$ https://example.org [R=302,NE,QSD,NC,L]\n# END htlinks\n")
        self.assertEqual(Document.parse(text).render(), text)


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.cfg = Config(base_url="https://sho.rt")
        self.cfg.page.home_url = "https://www.example.org/"
        self.cfg.page.contact = "me@example.org"
        self.links = [
            Link("talk", "https://slides.example.org/x", listed=True, comment="Slides <2026> & more"),
            Link("secret", "https://private.example.org/", note="not public"),
        ]

    def test_page_has_home_contact_source_and_listed_links_only(self):
        html = page.render(self.cfg, self.links)
        self.assertIn("<h1>sho.rt</h1>", html)
        self.assertIn('href="https://www.example.org/"', html)
        self.assertIn(">example.org</a>", html)
        self.assertIn('href="mailto:me@example.org">Contact</a>', html)
        self.assertIn(page.SOURCE_URL, html)
        self.assertIn('href="https://sho.rt/talk"', html)
        self.assertIn("Slides &lt;2026&gt; &amp; more", html)
        self.assertNotIn("secret", html)
        self.assertNotIn("private.example.org", html)
        self.assertNotIn("not public", html)
        self.assertTrue(page.is_ours(html.encode()))
        self.assertEqual(html, page.render(self.cfg, self.links))

    def test_optional_parts_can_be_left_out(self):
        self.cfg.page = type(self.cfg.page)(title="My <links>", source_link=False)
        html = page.render(self.cfg, [])
        self.assertIn("<h1>My &lt;links&gt;</h1>", html)
        for missing in ("<ul>", "<footer>", "Contact", page.SOURCE_URL):
            self.assertNotIn(missing, html)

    def test_unusable_addresses_are_not_linked(self):
        self.assertIsNone(page.home_href("javascript:alert(1)"))
        self.assertIsNone(page.contact_href("javascript:alert(1)"))
        self.assertIsNone(page.contact_href("call me"))
        self.assertIsNone(page.image_href("javascript:alert(1)"))
        self.assertIsNone(page.image_href("//evil.example/x.png"))
        self.assertEqual(page.image_href("/previews/ok.png"), "/previews/ok.png")
        self.assertEqual(page.image_href("https://example.org/ok.png"), "https://example.org/ok.png")
        self.assertEqual(page.contact_href("https://example.org/contact"), "https://example.org/contact")
        self.assertEqual(page.contact_href("mailto:a@b.c"), "mailto:a@b.c")

    def test_preview_image_and_top_nav_render(self):
        self.cfg.page.brand = "Dirk Primbs"
        self.cfg.page.nav_links = [
            {"label": "Home", "url": "https://primbs.ca/"},
            {"label": "Links", "url": "https://sho.rt/"},
            {"label": "Bad", "url": "javascript:alert(1)"},
        ]
        links = [
            Link("talk", "https://slides.example.org/x", listed=True,
                 comment="Talk slides", image="https://slides.example.org/card.png"),
            Link("plain", "https://example.org/p", listed=True, comment="No image"),
        ]
        html = page.render(self.cfg, links)
        self.assertIn("Dirk Primbs", html)
        self.assertIn('<a href="https://primbs.ca/">Home</a>', html)
        self.assertIn('<a href="https://sho.rt/" aria-current="page">Links</a>', html)
        self.assertNotIn("javascript:alert", html)
        self.assertIn('<img src="https://slides.example.org/card.png" alt="Talk slides"', html)
        self.assertEqual(html.count('class="card-media"'), 1)


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Config(base_url="https://example.com/", work_dir=self.tmp.name)
        self.htaccess, self.index = FakeServer(b"RewriteEngine On\n"), FakeServer()
        self.ws = Workspace(self.cfg, self.htaccess.download, self.htaccess.upload,
                            self.index.download, self.index.upload)
        self.ws.initialize()

    def tearDown(self):
        self.tmp.cleanup()

    def test_page_is_left_alone_while_switched_off(self):
        self.assertEqual(self.ws.preview_page(), (None, None))
        self.assertFalse(self.ws.push())
        self.assertIsNone(self.index.data)

    def test_switching_on_counts_as_a_change_and_publishes(self):
        self.cfg.page.enabled = True
        self.assertTrue(self.ws.has_local_changes())
        self.assertFalse(self.ws.htaccess_changed())
        self.assertTrue(self.ws.push())
        self.assertTrue(page.is_ours(self.index.data))
        self.assertEqual(self.htaccess.uploads, 0)
        self.assertFalse(self.ws.has_local_changes())
        self.assertFalse(self.ws.push())
        self.assertEqual(self.index.uploads, 1)

    def test_listing_a_link_updates_both_files(self):
        self.cfg.page.enabled = True
        self.ws.push()
        doc = self.ws.load()
        doc.add(Link("x", "https://example.org", listed=True, comment="An example"))
        self.ws.save(doc)
        self.assertTrue(self.ws.push())
        self.assertIn(b"An example", self.index.data)
        self.assertIn(b"#+ An example", self.htaccess.data)
        self.assertEqual((self.htaccess.uploads, self.index.uploads), (1, 2))
        self.assertTrue(any(p.name.endswith("server-index.html") for p in self.ws.backups.iterdir()))

    def test_settings_change_republishes_only_the_page(self):
        self.cfg.page.enabled = True
        self.ws.push()
        self.cfg.page.intro = "Hello"
        self.assertTrue(self.ws.has_local_changes())
        self.assertTrue(self.ws.push())
        self.assertEqual((self.htaccess.uploads, self.index.uploads), (0, 2))

    def test_foreign_index_is_not_replaced_without_asking(self):
        self.cfg.page.enabled = True
        self.index.data = b"<html>my own page</html>"
        doc = self.ws.load()
        doc.add(Link("x", "https://example.org"))
        self.ws.save(doc)
        with self.assertRaises(PageConflict):
            self.ws.push()
        self.assertEqual((self.htaccess.uploads, self.index.uploads), (0, 0))  # nothing half-published
        self.assertTrue(self.ws.push(replace_page=True))
        self.assertTrue(page.is_ours(self.index.data))
        saved = [p for p in self.ws.backups.iterdir() if p.name.endswith("server-index.html")]
        self.assertEqual(saved[0].read_bytes(), b"<html>my own page</html>")

    def test_local_preview_assets_are_uploaded_once(self):
        uploaded: dict[str, bytes] = {}
        ws = Workspace(
            self.cfg,
            self.htaccess.download,
            self.htaccess.upload,
            self.index.download,
            self.index.upload,
            upload_asset=lambda rel, data: uploaded.__setitem__(rel, data),
        )
        self.cfg.page.enabled = True
        ws.previews.mkdir(parents=True, exist_ok=True)
        (ws.previews / "shot.png").write_bytes(b"\x89PNGfake")
        doc = ws.load()
        doc.add(Link("shot", "https://example.org", listed=True, comment="Shot", image="/previews/shot.png"))
        ws.save(doc)
        self.assertTrue(ws.has_local_changes())
        self.assertTrue(ws.push())
        self.assertEqual(uploaded, {"previews/shot.png": b"\x89PNGfake"})
        self.assertFalse(ws.has_local_changes())
        # Updating the local screenshot marks changes pending and re-uploads only the asset.
        (ws.previews / "shot.png").write_bytes(b"\x89PNGv2")
        self.assertTrue(ws.has_local_changes())
        self.assertTrue(ws.push())
        self.assertEqual(uploaded["previews/shot.png"], b"\x89PNGv2")


class PreviewHelperTests(unittest.TestCase):
    def test_extract_og_image_priority_and_resolution(self):
        from htlinks import preview

        html = (
            '<html><head>'
            '<meta name="twitter:image" content="/tw.png">'
            '<meta property="og:image" content="/img/card.png">'
            '</head><body></body></html>'
        )
        self.assertEqual(preview.extract_og_image(html, "https://example.org/post/"), "https://example.org/img/card.png")

        tw_only = '<meta name="twitter:image" content="https://cdn.example.org/a.jpg">'
        self.assertEqual(preview.extract_og_image(tw_only, "https://example.org/"), "https://cdn.example.org/a.jpg")
        self.assertIsNone(preview.extract_og_image("<html><head></head></html>", "https://example.org/"))
        self.assertEqual(preview.safe_preview_filename("my/talk 2026"), "my-talk-2026.png")


if __name__ == "__main__":
    unittest.main()
