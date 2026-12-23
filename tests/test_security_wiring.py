"""Production wiring of docs/97 8.2 checks (token redaction, path/open, write gate, SQL, external args)."""
import io
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import elaboration
import reviews
import security_confidentiality as sc
import serve

TOKEN = "tok-ABCDEF1234567890"


class LogAndExport(unittest.TestCase):
    def handler(self, token=TOKEN):
        server = SimpleNamespace(state=SimpleNamespace(token=token))
        return SimpleNamespace(server=server, address_string=lambda: "127.0.0.1",
                               log_date_time_string=lambda: "now")

    def test_log_message_never_contains_the_session_token(self):
        err = io.StringIO()
        with patch.object(sys, "stderr", err):
            serve.Handler.log_message(self.handler(), "bad %s %s", "/x?token=" + TOKEN, "X-SAEL-Session: " + TOKEN)
        self.assertNotIn(TOKEN, err.getvalue())
        self.assertIn(sc.REDACTED, err.getvalue())

    def test_log_message_without_state_still_logs(self):
        err = io.StringIO()
        handler = self.handler()
        handler.server = SimpleNamespace()
        with patch.object(sys, "stderr", err):
            serve.Handler.log_message(handler, "plain %s", "line")
        self.assertIn("plain line", err.getvalue())

    def test_export_payload_drops_the_token(self):
        data = serve.redacted_export({"data": {"text": "see ?session=" + TOKEN + " and " + TOKEN}}, TOKEN)
        self.assertNotIn(TOKEN.encode(), data)

    def test_export_payload_without_secrets_is_unchanged(self):
        payload = {"data": {"text": "plain"}}
        self.assertEqual(serve.redacted_export(payload, TOKEN), serve.encode(payload))

    def test_serve_uses_redacted_export_for_all_export_routes(self):
        text = (ROOT / "src/sael/server/app.py").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"redacted_export\(", text)), 4)  # definition + three export routes


class ReadPath(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "project"
        self.root.mkdir()
        self.outside = Path(tmp.name) / "outside.txt"
        self.outside.write_bytes(b"secret")
        (self.root / "a.sv").write_bytes(b"module a; endmodule")
        self.handler = SimpleNamespace(state=SimpleNamespace(project=self.root))

    def open(self, path):
        return serve.Handler.open_source(self.handler, SimpleNamespace(path=path))

    def test_source_inside_project_is_opened(self):
        with self.open(self.root / "a.sv") as stream:
            self.assertEqual(stream.read(), b"module a; endmodule")

    def test_source_outside_project_is_refused(self):
        with self.assertRaises(ValueError):
            self.open(self.outside)

    def test_parent_traversal_is_refused(self):
        with self.assertRaises(ValueError):
            self.open(self.root / ".." / "outside.txt")

    def test_symlink_to_outside_is_refused(self):
        link = self.root / "link.sv"
        try:
            os.symlink(self.outside, link)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation not permitted")
        with self.assertRaises(ValueError):
            self.open(link)

    def test_serve_has_no_direct_source_open(self):
        text = (ROOT / "src/sael/server/app.py").read_text(encoding="utf-8")
        self.assertNotIn("source.path.open(", text.replace("stream = source.path.open(\"rb\")", ""))
        self.assertNotIn("src.path.open(", text)


class WriteGate(unittest.TestCase):
    model = SimpleNamespace(snapshot_id="snap-1", target_digest=lambda key: "dig-1")

    def check(self, body, record):
        reviews._check_sidecar_write(self.model, body, record, [])

    def test_review_with_matching_snapshot_and_digest_passes(self):
        self.check({"expectedSnapshotId": "snap-1", "targetId": "T", "targetDigest": "dig-1"}, {"kind": "Review"})

    def test_stale_snapshot_is_a_conflict(self):
        with self.assertRaises(reviews.Conflict):
            self.check({"expectedSnapshotId": "snap-0", "targetId": "T", "targetDigest": "dig-1"}, {"kind": "Review"})

    def test_stale_target_digest_is_a_conflict(self):
        with self.assertRaises(reviews.Conflict):
            self.check({"expectedSnapshotId": "snap-1", "targetId": "T", "targetDigest": "old"}, {"kind": "Review"})

    def test_disallowed_kind_is_rejected(self):
        with self.assertRaises(ValueError):
            self.check({"expectedSnapshotId": "snap-1"}, {"kind": "Artifact", "id": "X"})

    def test_missing_expected_snapshot_is_rejected(self):
        with self.assertRaises(ValueError):
            self.check({}, {"kind": "Trace", "id": "X"})


class SqlGate(unittest.TestCase):
    def test_bind_parameters_pass(self):
        with sqlite3.connect(":memory:", factory=serve.CheckedConnection) as db:
            db.execute("CREATE TABLE t (a TEXT)")
            db.execute("INSERT INTO t VALUES(?)", ("x'; DROP TABLE t; --",))
            self.assertEqual(db.execute("SELECT a FROM t WHERE a=?", ("x'; DROP TABLE t; --",)).fetchone()[0],
                             "x'; DROP TABLE t; --")

    def test_literal_and_count_mismatch_are_rejected(self):
        db = sqlite3.connect(":memory:", factory=serve.CheckedConnection)
        self.addCleanup(db.close)
        db.execute("CREATE TABLE t (a TEXT)")
        with self.assertRaises(ValueError):
            db.execute("SELECT * FROM t WHERE a='x'")
        with self.assertRaises(ValueError):
            db.execute("SELECT * FROM t WHERE a=?", ())


class ExternalGate(unittest.TestCase):
    def test_elaboration_worker_command_goes_through_the_allow_list(self):
        with patch.object(elaboration, "payload", return_value={}), \
                patch.object(sc, "check_external_args", side_effect=ValueError("blocked")) as gate, \
                patch.object(elaboration.subprocess, "run") as run:
            with self.assertRaises(ValueError):
                elaboration.run(SimpleNamespace())
        gate.assert_called_once()
        run.assert_not_called()

    def test_unlisted_flag_is_refused(self):
        with self.assertRaises(ValueError):
            sc.check_external_args([sys.executable, "x.py", "--evil"], {sys.executable: {"--worker"}})


if __name__ == "__main__":
    unittest.main()
