"""Initial browser indexing can be canceled without publishing a partial snapshot."""
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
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

    with TemporaryDirectory() as temporary, sync_playwright() as pw:
        project = Path(temporary) / "project"
        shutil.copytree(ROOT / "examples/sync_fifo", project)
        server = TestHTTPServer(("127.0.0.1", 0), serve.Handler)
        server.project = project
        server.state = serve.State(server)
        old = server.state.refresh()
        server_thread = Thread(target=server.serve_forever, daemon=True)
        server.test_thread = server_thread
        server_thread.start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page()
        page.set_default_timeout(15000)
        url = f"http://127.0.0.1:{server.server_port}/"
        page.goto(url)
        title = page.locator("header strong").first
        expect(title).not_to_have_text("読込中")
        old_title = title.text_content()

        def served_snapshot():
            return page.evaluate("fetch('/api/status',{cache:'no-store'}).then(r=>r.json()).then(s=>s.snapshotId)")

        def assert_old_still_shown(case):
            assert server.state.versions[0] is old, case
            assert served_snapshot() == old.snapshot_id, case
            assert title.text_content() == old_title, case
            page.reload()
            expect(title).to_have_text(old_title)
            assert served_snapshot() == old.snapshot_id, case

        def run_job(**kwargs):
            job_id = server.state._start_index_job(force=True)
            server.state.index_thread.join(timeout=20)
            return server.state.index_job(job_id)

        # Failure with a published snapshot.
        with patch.object(serve.model_loader, "load", side_effect=RuntimeError("boom")):
            assert run_job()["state"] == "failed"
            expect(page.locator("#fresh")).to_have_text("更新失敗・再読込", timeout=15000)
            assert_old_still_shown("failure")

        # Cancellation with a published snapshot.
        entered.clear()
        real_load = serve.model_loader.load
        with patch.object(serve.model_loader, "load", side_effect=slow_index):
            server.state._start_index_job(force=True)
            assert entered.wait(timeout=5)
            expect(page.locator("#fresh")).to_contain_text("索引をキャンセル", timeout=15000)
            expect(page.locator("#index-state")).to_contain_text("旧snapshot", timeout=15000)
            page.locator("#fresh").click()
            server.state.index_thread.join(timeout=5)
            assert server.state.index_state == "canceled"
            assert_old_still_shown("cancel")
            expect(page.locator("#fresh")).to_have_text("索引を再試行（現行版を保持）", timeout=15000)
            expect(page.locator("#index-state")).to_be_hidden(timeout=15000)

        # Source deletion.
        source = project / "rtl/sync_fifo.sv"
        original = source.read_bytes()
        source.unlink()
        server.state.suppressed_signature = None
        job = run_job()
        assert job["state"] == "failed" and "登録原文" in job["message"], job
        assert_old_still_shown("deletion")
        source.write_bytes(original)

        # Control: a successful reindex switches only after publication.
        spec = project / "specs/fifo.md"
        spec.write_bytes(spec.read_bytes() + b"\n\nappended\n")
        server.state.suppressed_signature = None
        gate, loaded = Event(), Event()

        def gated_load(*args, **kwargs):
            loaded.set()
            assert gate.wait(timeout=10)
            return real_load(*args, **kwargs)

        with patch.object(serve.model_loader, "load", side_effect=gated_load):
            job_id = server.state._start_index_job(force=True)
            assert loaded.wait(timeout=5)
            expect(page.locator("#index-state")).to_contain_text("旧snapshot", timeout=15000)
            assert_old_still_shown("before publication")
            gate.set()
            server.state.index_thread.join(timeout=30)
        assert server.state.index_job(job_id)["state"] == "completed"
        new = server.state.versions[0]
        assert new.snapshot_id != old.snapshot_id
        assert served_snapshot() == new.snapshot_id
        expect(page.locator("#fresh")).to_have_text("新版を開く", timeout=15000)
        page.locator("#fresh").click()
        page.wait_for_load_state()
        expect(title).not_to_have_text("読込中")
        assert served_snapshot() == new.snapshot_id
        browser.close()
        server.__exit__(None, None, None)
