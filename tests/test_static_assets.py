import gzip
import http.client
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from static_assets import AssetCache, matches_etag
import serve


class StaticAssetsTest(unittest.TestCase):
    def test_viewer_modules_are_allowed(self):
        modules = [path.name for path in (ROOT / "viewer").iterdir()
                   if path.suffix in {".js", ".mjs"}]
        self.assertTrue(modules)
        self.assertEqual([], sorted(name for name in modules if "/" + name not in serve.STATIC))

    def test_allowed_files_exist(self):
        self.assertEqual([], sorted(path for path in serve.STATIC if path != "/"
                                    and not (ROOT / "viewer" / path.lstrip("/")).is_file()))

    def test_cache_refresh_and_etags(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "app.js"
            path.write_bytes(b"a" * 20000)
            cache = AssetCache()
            first = cache.get(path)
            self.assertIs(first, cache.get(path))
            self.assertEqual(gzip.decompress(first.compressed), first.body)
            self.assertTrue(matches_etag('"other", ' + first.etag, first.etag))
            path.write_bytes(b"changed")
            second = cache.get(path)
            self.assertNotEqual(first.etag, second.etag)
            self.assertIsNone(second.compressed)

    def test_http_revalidation_and_private_api(self):
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = serve.PROJECT
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                connection = http.client.HTTPConnection("127.0.0.1", server.server_port)
                connection.request("GET", "/app.js", headers={"Accept-Encoding": "gzip"})
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.getheader("Cache-Control"), "no-cache")
                self.assertEqual(response.getheader("Content-Encoding"), "gzip")
                etag = response.getheader("ETag")
                self.assertIn(b"setup", gzip.decompress(response.read()))
                connection.request("GET", "/app.js", headers={"If-None-Match": etag})
                response = connection.getresponse()
                self.assertEqual(response.status, 304)
                self.assertEqual(response.read(), b"")
                connection.request("GET", "/?metrics=1")
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIn(b"<!doctype html", response.read().lower())
                connection.request("GET", "/api/unknown")
                response = connection.getresponse()
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
                response.read()
                connection.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
