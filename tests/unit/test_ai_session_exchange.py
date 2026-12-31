from pathlib import Path
import tempfile
import unittest

import ai_session_exchange as exchange
from ai_task_planner import digest


class ExchangeTest(unittest.TestCase):
    def test_local_export_and_bound_result(self):
        with tempfile.TemporaryDirectory() as root:
            pkg = dict(taskId="task", attempt="a", generation=1, contractHeader={},
                       primary=[dict(occurrenceId="x", source=dict(text="source"))], supplementary=[])
            pkg["packageDigest"] = digest(pkg)
            result = exchange.export(root, pkg)
            self.assertFalse(result["externalSent"])
            self.assertEqual(exchange.export(root, pkg), result)
            path = Path(root) / result["bundle"]["result"]
            path.write_text('{"type":"header"}', encoding="utf-8")
            self.assertEqual(exchange.read_result(root, pkg["packageDigest"], pkg)["generation"], 1)
            with self.assertRaises(ValueError):
                exchange.read_result(root, "0"*64, pkg)
            with self.assertRaises(ValueError):
                exchange.path_for(root, "../x", ".json")

    def test_bundle_cannot_fall_back_to_legacy_result(self):
        with tempfile.TemporaryDirectory() as root:
            pkg = dict(taskId="task", attempt="a", generation=1, contractHeader={},
                       primary=[dict(occurrenceId="x", source=dict(text="source"))], supplementary=[])
            pkg["packageDigest"] = digest(pkg)
            result = exchange.export(root, pkg)
            legacy = Path(root) / ".sael" / "exchange" / (pkg["packageDigest"] + ".result.jsonl")
            legacy.write_text("unbound", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "bundle result unavailable"):
                exchange.read_result(root, pkg["packageDigest"], pkg)
            (Path(root) / result["bundle"]["result"]).write_text("bound", encoding="utf-8")
            manifest = Path(root) / result["bundle"]["manifest"]
            manifest.write_text("tampered", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "exchange bundle changed"):
                exchange.read_result(root, pkg["packageDigest"], pkg)
