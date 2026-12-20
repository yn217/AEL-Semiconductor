"""Initial browser indexing can be canceled without publishing a partial snapshot."""
import sys
from pathlib import Path
from threading import Event, Thread
from playwright.sync_api import expect, sync_playwright
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import serve
import source_index


class TestHTTPServer(serve.ThreadingHTTPServer):
    def __exit__(self, *args):
        self.shutdown()
        thread = getattr(self, "test_thread", None)
        if thread:
            thread.join(timeout=2)
        return super().__exit__(*args)


entered = Event()


def slow_index(_project, _profile, *, previous=None, cancel_event=None, **_kwargs):
    entered.set()
    if not cancel_event.wait(timeout=10):
        raise TimeoutError("browser did not cancel initial indexing")
    raise source_index.IndexCancelled("project indexing canceled")


if __name__ == "__main__":
    with sync_playwright() as pw, TestHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server_thread = Thread(target=server.serve_forever, daemon=True)
        server.test_thread = server_thread
        server_thread.start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page()
        page.set_default_timeout(5000)
        with patch.object(serve.model_loader, "load", side_effect=slow_index):
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            expect(page.locator("#fresh")).to_have_text("索引をキャンセル")
            assert entered.wait(timeout=2)
            page.locator("#fresh").click()
            expect(page.locator("#notice")).to_contain_text("公開snapshotは変更されていません")
            assert server.state.versions == ()
            assert server.state.index_state == "canceled"
        with patch.object(serve.model_loader, "load", side_effect=ModuleNotFoundError("jsonschema")):
            page.reload()
            expect(page.locator("#notice")).to_contain_text("requirements.txt")
            assert server.state.index_state == "failed"
        browser.close()
