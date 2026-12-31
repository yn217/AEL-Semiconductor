import gzip
import http.client
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from concurrent.futures import ThreadPoolExecutor
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from static_assets import AssetCache, matches_etag
import serve


class StaticAssetsTest(unittest.TestCase):
    def test_cache_enforces_byte_and_entry_budgets(self):
        with TemporaryDirectory() as tmp:
            paths = [Path(tmp) / (str(i) + '.js') for i in range(4)]
            for path, size in zip(paths, (4, 4, 4, 20)):
                path.write_bytes(b'x' * size)
            cache = AssetCache(max_entries=2, max_bytes=9)
            first = cache.get(paths[0])
            cache.get(paths[1])
            self.assertIs(first, cache.get(paths[0]))
            cache.get(paths[2])
            self.assertNotIn(paths[1], cache.entries)
            self.assertEqual(cache.cached_bytes, 8)
            cache.get(paths[3])
            self.assertNotIn(paths[3], cache.entries)
            self.assertIs(first, cache.get(paths[0]))
            paths[0].write_bytes(b'changed')
            cache.get(paths[0])
            self.assertEqual(cache.cached_bytes, 7)
            self.assertNotIn(paths[2], cache.entries)

    def test_viewer_modules_are_allowed(self):
        modules = [path.relative_to(ROOT / "viewer").as_posix() for path in (ROOT / "viewer").rglob("*")
                   if path.suffix in {".js", ".mjs"}]
        self.assertTrue(modules)
        self.assertEqual([], sorted(name for name in modules if "/" + name not in serve.STATIC))

    def test_allowed_files_exist(self):
        self.assertEqual([], sorted(path for path in serve.STATIC
                                    if not (ROOT / "viewer" / serve.resolve_static(path)).is_file()))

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

    def test_parallel_assets_share_only_the_same_file(self):
        with TemporaryDirectory() as tmp:
            slow, fast = Path(tmp) / 'slow.js', Path(tmp) / 'fast.js'
            slow.write_bytes(b'slow')
            fast.write_bytes(b'fast')
            entered, release = Event(), Event()
            reads = []

            class SlowCache(AssetCache):
                def read_asset(self, path):
                    reads.append(path)
                    if path == slow:
                        entered.set()
                        if not release.wait(5):
                            raise TimeoutError('test did not release read')
                    return super().read_asset(path)

            cache = SlowCache()
            with ThreadPoolExecutor(max_workers=3) as pool:
                first = pool.submit(cache.get, slow)
                try:
                    self.assertTrue(entered.wait(5))
                    same = pool.submit(cache.get, slow)
                    self.assertEqual(pool.submit(cache.get, fast).result(5).body, b'fast')
                finally:
                    release.set()
                self.assertIs(first.result(5), same.result(5))
            self.assertEqual(reads.count(slow), 1)

    def test_failed_read_releases_file_for_retry(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'app.js'
            path.write_bytes(b'hello')

            class FailingCache(AssetCache):
                fail = True

                def read_asset(self, path):
                    if self.fail:
                        self.fail = False
                        raise OSError('read failed')
                    return super().read_asset(path)

            cache = FailingCache()
            with self.assertRaises(OSError):
                cache.get(path)
            self.assertEqual(cache.get(path).body, b'hello')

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
