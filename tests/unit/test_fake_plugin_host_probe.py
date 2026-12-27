import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.integration import fake_plugin_host_probe as probe


class FakePluginHostProbeTest(unittest.TestCase):
    def test_fixed_fixture_outcomes(self):
        for mode, status in (("ok", "ok"), ("crash", "crashed"),
                             ("partial_then_crash", "crashed"),
                             ("partial_exit0", "invalid_response"),
                             ("hang", "timeout"), ("huge", "oversize")):
            with self.subTest(mode=mode):
                result = probe.probe_fake_plugin(mode, timeout_s=0.5)
                self.assertEqual(result["hostResult"]["status"], status)
                if status != "ok":
                    self.assertIsNone(result["hostResult"]["result"])
                else:
                    self.assertEqual(result["hostResult"]["result"]["items"], [1, 2, 3])

    def test_size_and_limit_rejections(self):
        result = probe.probe_fake_plugin("ok", max_response_bytes=10)
        self.assertEqual(result["hostResult"]["status"], "oversize")
        result = probe.probe_fake_plugin("ok", timeout_s=100)
        self.assertEqual(result["hostResult"]["status"], "rejected")

    def test_pinned_fixture_and_no_arbitrary_modes(self):
        self.assertEqual(probe.fixture_digest(b"a\r\nb\r\n"), probe.fixture_digest(b"a\nb\n"))
        with patch.object(probe.plugin_host, "run_plugin") as host:
            with self.assertRaises(ValueError):
                probe.probe_fake_plugin("arbitrary-command")
            with patch.object(probe, "fixture_digest", return_value="wrong"):
                with self.assertRaises(ValueError):
                    probe.probe_fake_plugin("ok")
            host.assert_not_called()


if __name__ == "__main__":
    unittest.main()
