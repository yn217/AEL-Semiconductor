import tempfile
import unittest
from pathlib import Path

import golden_oracle as oracle
import golden_workbench as golden


class GoldenWorkbenchTests(unittest.TestCase):
    def test_oracle_keeps_undefined_and_conflict(self):
        self.assertEqual(oracle.fifo(dict(reset=0, full=0, wr_req=1), "wr_accept")["value"], 1)
        self.assertEqual(oracle.fifo(dict(reset=0, full=1, wr_req=1, rd_accept=1), "wr_accept")["state"],
                         "UNDEFINED")
        self.assertEqual(oracle.fifo({}, "wr_accept")["state"], "UNDEFINED")
        self.assertEqual(len(oracle.fifo_table()), 16)
        rules = [dict(id="a", output="x", when={"a": 1}, value=0),
                 dict(id="b", output="x", when={"a": 1}, value=1)]
        self.assertEqual(oracle.resolve(rules, {"a": 1}, "x")["state"], "CONFLICT")

    def test_independent_annotation_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def call(op, actor="author", **p):
                return golden.action(root, op, actor, "test", p)
            did = call("golden-generate")["draftId"]
            body = golden.generate(root)
            self.assertEqual(len(body["cases"]), 40)
            annotation = {c["caseId"]: [o["statement"] for o in c["objects"] if o["kind"] == "ATOMIC_REQUIREMENT"]
                          for c in body["cases"]}
            with self.assertRaises(ValueError):
                call("golden-annotation-preview", "annotator", draftId=did, annotation=annotation)
            package = call("golden-blind-package", "annotator", draftId=did)
            self.assertFalse(package["goldIncluded"])
            pv = call("golden-annotation-preview", "annotator", draftId=did, annotation=annotation)
            call("golden-annotation", "annotator", draftId=did, annotation=annotation, previewDigest=pv["previewDigest"])
            rv = call("golden-review-preview", "reviewer", draftId=did, decisions={})
            call("golden-review", "reviewer", draftId=did, decisions={}, previewDigest=rv["previewDigest"])
            self.assertEqual(call("golden-export", draftId=did)["dataset"]["revision"], did)
            with self.assertRaises(ValueError):
                call("golden-generate", partition="HOLDOUT")


if __name__ == "__main__":
    unittest.main()
