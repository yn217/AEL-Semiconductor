from pathlib import Path
import tempfile
import unittest

import ai_session_exchange as exchange
from ai_task_planner import digest


class ExchangeTest(unittest.TestCase):
    def test_local_export_and_bound_result(self):
        with tempfile.TemporaryDirectory() as root:
            pkg = dict(attempt="a", generation=1, primary=[dict(id="x")])
            pkg["packageDigest"] = digest(pkg)
            result = exchange.export(root, pkg)
            self.assertFalse(result["externalSent"])
            self.assertEqual(exchange.export(root, pkg), result)
            path = Path(root) / ".sael" / "exchange" / (pkg["packageDigest"] + ".result.jsonl")
            path.write_text('{"type":"header"}', encoding="utf-8")
            self.assertEqual(exchange.read_result(root, pkg["packageDigest"], pkg)["generation"], 1)
            with self.assertRaises(ValueError):
                exchange.read_result(root, "0"*64, pkg)
            with self.assertRaises(ValueError):
                exchange.path_for(root, "../x", ".json")
