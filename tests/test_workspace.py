import tempfile
import unittest
from pathlib import Path

from htlinks.config import Config
from htlinks.htaccess import Link
from htlinks.workspace import SyncConflict, Workspace


class FakeServer:
    def __init__(self, data=None):
        self.data = data

    def download(self):
        return self.data

    def upload(self, data):
        self.data = data


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Config(base_url="https://example.com/", work_dir=self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def ws(self, server):
        return Workspace(self.cfg, server.download, server.upload)

    def test_first_run_without_server_file_builds_skeleton(self):
        server = FakeServer()
        ws = self.ws(server)
        result = ws.initialize()
        self.assertEqual(result.action, "skeleton")
        self.assertTrue(ws.has_local_changes())
        self.assertTrue(ws.push())
        self.assertEqual(server.data, ws.read_bytes())
        self.assertFalse(ws.has_local_changes())

    def test_first_run_downloads_and_offers_adoption(self):
        server = FakeServer(b"RewriteEngine On\nRewriteRule ^a/?$ https://example.org/ [R=302,L]\n")
        ws = self.ws(server)
        result = ws.initialize()
        self.assertEqual(result.action, "downloaded")
        self.assertEqual([l.slug for l in result.adoptable], ["a"])
        self.assertFalse(ws.has_local_changes())
        ws.adopt()
        self.assertTrue(ws.has_local_changes())

    def test_push_refuses_when_server_changed(self):
        server = FakeServer(b"RewriteEngine On\n")
        ws = self.ws(server)
        ws.initialize()
        doc = ws.load()
        doc.add(Link("x", "https://example.org"))
        ws.save(doc)
        server.data = b"# edited elsewhere\nRewriteEngine On\n"
        with self.assertRaises(SyncConflict):
            ws.push()
        self.assertTrue(ws.push(force=True))
        self.assertTrue(any("server" in p.name for p in ws.backups.iterdir()))

    def test_pull_refuses_to_drop_local_changes(self):
        server = FakeServer(b"RewriteEngine On\n")
        ws = self.ws(server)
        ws.initialize()
        doc = ws.load()
        doc.add(Link("x", "https://example.org"))
        ws.save(doc)
        server.data = b"RewriteEngine On\n# new\n"
        with self.assertRaises(SyncConflict):
            ws.pull()
        self.assertTrue(ws.pull(force=True))
        self.assertEqual(ws.read_bytes(), server.data)

    def test_backups_are_pruned(self):
        self.cfg.keep_backups = 2
        server = FakeServer(b"RewriteEngine On\n")
        ws = self.ws(server)
        ws.initialize()
        for i in range(5):
            server.data = f"RewriteEngine On\n# {i}\n".encode()
            ws.pull()
        self.assertLessEqual(len(list(ws.backups.iterdir())), 2)


if __name__ == "__main__":
    unittest.main()
