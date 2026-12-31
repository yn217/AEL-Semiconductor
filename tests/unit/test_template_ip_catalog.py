import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import template_ip_catalog as T


def fifo(version, depth_max=64, **kw):
    r = {"templateId": "sync_fifo", "version": version, "kind": "sync_fifo", "status": "approved",
         "parameters": [{"id": "DEPTH", "type": "integer", "domain": [1, depth_max]}],
         "ports": [{"name": "push", "direction": "in", "width": 1},
                   {"name": "din", "direction": "in", "width": 32}],
         "assumptions": ["single_clock"], "dependencies": []}
    r.update(kw)
    return r


def inst(**kw):
    i = {"kind": "sync_fifo", "values": {"DEPTH": 16},
         "ports": {"push": {"direction": "in", "width": 1}, "din": {"direction": "in", "width": 32}},
         "facts": {"single_clock": True}}
    i.update(kw)
    return i


class CatalogTests(unittest.TestCase):
    def test_two_versions_differ(self):
        c = T.Catalog([fifo("1.0", 8), fifo("2.0", 64)])
        res = T.compare_versions(c, "sync_fifo", inst())
        self.assertEqual([r["status"] for r in res], [T.INCOMPATIBLE, T.COMPATIBLE])
        self.assertEqual(res[0]["diagnostics"][0]["code"], "CAT-004")

    def test_immutable(self):
        release = fifo("1.0")
        c = T.Catalog([release])
        release["parameters"][0]["domain"][1] = 1
        c.get("sync_fifo", "1.0")["parameters"][0]["domain"][1] = 2
        self.assertEqual(c.get("sync_fifo", "1.0")["parameters"][0]["domain"][1], 64)
        with self.assertRaises(ValueError):
            c.add(fifo("1.0", 4))

    def test_not_applicable_kind(self):
        c = T.Catalog([fifo("1.0")])
        r = T.evaluate(c, c.get("sync_fifo", "1.0"), inst(kind="arbiter"))
        self.assertEqual(r["status"], T.INCOMPATIBLE)
        self.assertEqual(r["diagnostics"][0]["code"], "not_applicable")

    def test_missing_dependency_unknown(self):
        dep = [{"templateId": "gray", "version": "1.0"}]
        c = T.Catalog([fifo("1.0", dependencies=dep)])
        r = T.evaluate(c, c.get("sync_fifo", "1.0"), inst())
        self.assertEqual(r["status"], T.UNKNOWN)
        self.assertIn("CAT-001", [d["code"] for d in r["diagnostics"]])
        self.assertEqual(c.versions("gray"), [])

    def test_cycle(self):
        a = fifo("1.0", dependencies=[{"templateId": "b", "version": "1"}])
        b = {"templateId": "b", "version": "1", "kind": "x", "status": "approved",
             "dependencies": [{"templateId": "sync_fifo", "version": "1.0"}]}
        c = T.Catalog([a, b])
        d = [x for x in T.check_dependencies(c, a) if x["code"] == "CAT-003"]
        self.assertEqual(d[0]["path"], ["sync_fifo@1.0", "b@1", "sync_fifo@1.0"])
        self.assertEqual(T.evaluate(c, a, inst())["status"], T.INCOMPATIBLE)

    def test_unknown_assumption_and_width(self):
        c = T.Catalog([fifo("1.0")])
        rel = c.get("sync_fifo", "1.0")
        self.assertEqual(T.evaluate(c, rel, inst(facts={}))["status"], T.UNKNOWN)
        p = inst()["ports"]
        p["din"] = {"direction": "in", "width": None}
        self.assertEqual(T.evaluate(c, rel, inst(ports=p))["status"], T.UNKNOWN)

    def test_port_mismatch_and_missing_param(self):
        c = T.Catalog([fifo("1.0")])
        rel = c.get("sync_fifo", "1.0")
        p = inst()["ports"]
        p["din"] = {"direction": "out", "width": 16}
        self.assertEqual(T.evaluate(c, rel, inst(ports=p))["status"], T.INCOMPATIBLE)
        self.assertEqual(T.evaluate(c, rel, inst(values={}))["status"], T.UNKNOWN)

    def test_revoked_and_no_mutation(self):
        rel = fifo("1.0", status="revoked")
        c = T.Catalog([rel])
        before = copy.deepcopy((rel, inst()))
        r = T.evaluate(c, rel, inst())
        self.assertEqual(r["status"], T.INCOMPATIBLE)
        self.assertEqual((rel, inst()), before)
        self.assertEqual(c.versions("sync_fifo"), ["1.0"])

    def test_modified_manifest_cannot_override_registered_release(self):
        c = T.Catalog([fifo("1.0", status="revoked")])
        altered = c.get("sync_fifo", "1.0")
        altered["status"] = "approved"
        result = T.evaluate(c, altered, inst())
        self.assertEqual(result["status"], T.UNKNOWN)
        self.assertEqual(result["diagnostics"][0]["code"], "CAT-002")
        self.assertEqual(T.evaluate(c, c.get("sync_fifo", "1.0"), inst())["status"], T.INCOMPATIBLE)

    def test_invalid_release_and_unapproved_dependencies(self):
        for release in (fifo(""), fifo("1", status=None), fifo("1", kind=None)):
            with self.assertRaises(ValueError):
                T.Catalog([release])
        dep = fifo("1", templateId="dep", status="revoked")
        root = fifo("1", dependencies=[dict(templateId="dep", version="1")])
        c = T.Catalog([root, dep])
        result = T.evaluate(c, root, inst())
        self.assertEqual(result["status"], T.INCOMPATIBLE)
        self.assertIn("CAT-012", [d["code"] for d in result["diagnostics"]])

    def test_invalid_domain_and_width_remain_unknown(self):
        release = fifo("1", parameters=[dict(id="DEPTH", type="integer", domain=[9, 1])],
                       ports=[dict(name="push", direction="in", width=-1)])
        result = T.evaluate(T.Catalog([release]), release, inst())
        self.assertEqual(result["status"], T.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
