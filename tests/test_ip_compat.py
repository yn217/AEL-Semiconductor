import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ip_compat import compare_releases

A = {"ipId": "fifo", "releaseId": "A",
     "ports": [{"name": "clk", "direction": "input", "width": 1, "type": "logic"},
               {"name": "din", "direction": "input", "width": 8, "type": "logic"},
               {"name": "dout", "direction": "output", "width": 8, "type": "logic"}],
     "parameters": [{"name": "DEPTH", "default": 8, "type": "int"}],
     "domains": [{"name": "core", "kind": "clock", "clock": "clk", "reset": "rst_n"}]}


def variant(**edit):
    b = copy.deepcopy(A)
    b["releaseId"] = "B"
    b.update(edit)
    return b


class IpCompatTest(unittest.TestCase):
    def test_identical_content_new_release_is_scoped_only(self):
        r = compare_releases(A, variant())
        self.assertEqual(r["status"], "compatible_scoped")
        self.assertFalse(r["approved"])
        self.assertFalse(r["autoReplace"])

    def test_parameter_default_change_is_unknown_not_compatible(self):
        b = variant(parameters=[{"name": "DEPTH", "default": 12, "type": "int"}])
        r = compare_releases(A, b)
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(r["axes"]["parameters"][0]["fields"]["default"], {"old": 8, "new": 12})

    def test_port_width_change_incompatible(self):
        ports = copy.deepcopy(A["ports"])
        ports[1]["width"] = 16
        self.assertEqual(compare_releases(A, variant(ports=ports))["status"], "incompatible_candidate")

    def test_new_required_input_incompatible_but_optional_ok(self):
        extra = {"name": "en", "direction": "input", "width": 1, "type": "logic"}
        self.assertEqual(compare_releases(A, variant(ports=A["ports"] + [extra]))["status"],
                         "incompatible_candidate")
        extra = dict(extra, required=False)
        self.assertEqual(compare_releases(A, variant(ports=A["ports"] + [extra]))["status"],
                         "compatible_scoped")

    def test_domain_change_incompatible(self):
        d = [{"name": "core", "kind": "clock", "clock": "clk", "reset": "arst"}]
        self.assertEqual(compare_releases(A, variant(domains=d))["status"], "incompatible_candidate")

    def test_same_release_id_changed_content_rejected(self):
        b = variant(parameters=[{"name": "DEPTH", "default": 16, "type": "int"}])
        b["releaseId"] = "A"
        self.assertEqual(compare_releases(A, b)["status"], "incompatible_candidate")

    def test_missing_axis_and_different_ip_unknown(self):
        b = variant()
        del b["domains"]
        self.assertEqual(compare_releases(A, b)["status"], "unknown")
        self.assertEqual(compare_releases(A, variant(ipId="other"))["status"], "unknown")

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            compare_releases(A, {"ipId": "fifo"})
        with self.assertRaises(ValueError):
            compare_releases(A, variant(ports=[{"name": "x"}, {"name": "x"}]))


if __name__ == "__main__":
    unittest.main()
