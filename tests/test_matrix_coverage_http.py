"""AT-026: exercise the actual Workbench matrix and coverage HTTP routes."""
from contextlib import contextmanager
from pathlib import Path
import json
import shutil
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import serve


@contextmanager
def matrix_server(model):
    class Handler(serve.Handler):
        def log_message(self, *_args):
            pass

    with serve.WorkbenchHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.project, server.profile = model.root, model.profile
        server.state = serve.State(server)
        # Exercise the server-side matrix pagination used by large projects.
        with patch.object(serve, "EAGER_LIMIT", 0):
            server.state.publish(model)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def get(route, **query):
            base = f"http://127.0.0.1:{server.server_port}/api/browse/{model.snapshot_id}"
            url = f"{base}/{route}" + ("?" + urlencode(query) if query else "")
            with urlopen(url, timeout=10) as response:
                return json.load(response)

        try:
            yield get
        finally:
            server.shutdown()
            thread.join(timeout=5)


class CoverageHTTPTest(unittest.TestCase):
    def test_obligation_denominators_and_row_filters_with_and_without_applicable_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            project = shutil.copytree(ROOT / "examples/sync_fifo", Path(directory) / "fifo")
            sidecar = project / ".sael"
            eligible = "OB-003-01-01"
            excluded = "OB-003-01-02"
            paths = sorted((sidecar / "obligations").glob("*.json"))
            contents = {p: json.loads(p.read_bytes()) for p in paths}
            approval_id = "REV-AT026-NA"
            for path, record in contents.items():
                record["applicability"] = ("NA" if record["id"] == excluded else
                                           "applicable" if record["id"] == eligible else "undecided")
                if record["id"] == excluded:
                    record["reviewId"] = approval_id
                path.write_text(json.dumps(record), encoding="utf-8")
            first = model_loader.load(project)
            approval = dict(schemaVersion=1, kind="Review", id=approval_id, revision=1,
                title="Test fixture only", reviewer="fixture", owner="fixture", lifecycle="reviewed",
                targetId=excluded, targetDigest=first.target_digest(excluded),
                profileDigest=model_loader.digest(first.profiles[first.profile]), previousReviewId=None,
                decision="approved", reason="AT-026 synthetic applicability approval",
                reviewedAt="2026-01-01T00:00:00Z")
            review_dir = sidecar / "reviews"
            review_dir.mkdir(exist_ok=True)
            (review_dir / f"{approval_id}.json").write_text(json.dumps(approval), encoding="utf-8")

            for applicable in (1, 0):
                with self.subTest(applicable=applicable):
                    path = sidecar / "obligations" / f"{eligible}.json"
                    record = contents[path]
                    record["applicability"] = "applicable" if applicable else "undecided"
                    path.write_text(json.dumps(record), encoding="utf-8")
                    model = model_loader.load(project)
                    self.assertFalse(model.fatal)
                    with matrix_server(model) as get:
                        original = get("matrix-coverage")["summary"]
                        all_rows = get("matrix")
                        total = all_rows["total"]
                        self.assertEqual(len(all_rows["items"]), total)
                        self.assertEqual(original["counts"], dict(applicable=applicable, na=1,
                            undecided=total - 1 - applicable, plan=0, implementation=0, evaluated=0, passed=0))
                        self.assertEqual(original["rates"]["applicability"]["denominator"], total)
                        self.assertEqual(original["rates"]["applicability"]["numerator"], 1+applicable)
                        for key in ("plan", "implementation", "evaluated", "passed"):
                            self.assertEqual(original["rates"][key], dict(
                                numerator=0, denominator=applicable, percent=0 if applicable else None))
                        self.assertEqual(get("functional-coverage")["items"], [])
                        self.assertEqual(original["functionalCoverage"]["measurements"], 0)

                        na = get("matrix", flag="対象外・承認済み")
                        self.assertEqual([r["ob"]["id"] for r in na["items"]], [excluded])
                        pending = get("matrix", flag="適用未決")
                        self.assertEqual(pending["total"], total - 1 - applicable)
                        evidence_gap = get("matrix", flag="証跡不足", term=eligible.lower())
                        self.assertEqual([r["ob"]["id"] for r in evidence_gap["items"]], [eligible])
                        self.assertEqual(get("matrix", flag="証跡不足", term=excluded.lower())["total"], 0)
                        self.assertEqual(get("matrix-coverage")["summary"], original)


if __name__ == "__main__":
    unittest.main()
