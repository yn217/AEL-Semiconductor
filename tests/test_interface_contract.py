import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from interface_contract import connections


def edge(instance, module, ports, mode="named"):
    return {"instance": instance, "module": module, "connectionMode": mode,
            "connections": [{"name": n, "expression": e} for n, e in ports],
            "connectionCount": len(ports), "artifactId": "A", "resolution": "resolved"}


def page(items, **extra):
    return {"status": "available", "module": "top", "artifactId": "T", "items": items,
            "total": len(items), "start": 0, **extra}


class ConnectionsTest(unittest.TestCase):
    def test_same_module_instances_stay_distinct_and_order_kept(self):
        result = connections(page([edge("u1", "ip", [("o", "bus[7:0]")]),
                                   edge("u0", "ip", [("i", "bus[7:0]")])]))
        self.assertEqual(result["total"], 1)
        item = result["items"][0]
        self.assertEqual([e["instance"] for e in item["endpoints"]], ["u1", "u0"])
        self.assertEqual(item["slice"], [0, 7])
        self.assertTrue(result["complete"])

    def test_unknown_not_confirmed(self):
        item = connections(page([edge("a", "x", [("p", "n")]), edge("b", "y", [("q", "n")])]))["items"][0]
        self.assertEqual((item["direction"], item["compatibility"]), ("unknown", "unknown"))
        self.assertEqual((item["sides"]["spec"], item["sides"]["sva"]), ("unknown", "unknown"))

    def test_different_slices_not_joined(self):
        result = connections(page([edge("a", "x", [("p", "n[3:0]")]), edge("b", "y", [("q", "n[7:4]")])]))
        self.assertEqual(result["items"], [])

    def test_unsupported_and_truncated_are_incomplete(self):
        result = connections(page([edge("a", "x", [], mode="unsupported")]))
        self.assertFalse(result["complete"])
        self.assertEqual(result["skipped"][0]["instance"], "a")
        truncated = edge("c", "x", [("p", "n")])
        truncated["connectionCount"] = 150
        self.assertFalse(connections(page([truncated]))["complete"])

    def test_page_not_available_and_partial_page(self):
        self.assertEqual(connections({"status": "ambiguous", "items": []})["items"], [])
        self.assertFalse(connections(page([], total=5))["complete"])


if __name__ == "__main__":
    unittest.main()
