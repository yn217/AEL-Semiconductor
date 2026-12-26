import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mutation_workbench as workbench
import structured_mutation as mutation


class MutationWorkbenchTests(unittest.TestCase):
    def test_typed_chain_and_preconditions(self):
        text = "limit 16 cycles 4"
        nodes = [dict(id="a", kind="boundary", fields=dict(value=16),
                      spans=dict(value=dict(start=6, end=8, text="16"))),
                 dict(id="b", kind="latency", fields=dict(cycles=4),
                      spans=dict(cycles=dict(start=16, end=17, text="4")))]
        self.assertEqual(len(mutation.registry()), 50)
        rec = mutation.chain(dict(text=text, nodes=nodes), ["MUT-023", "MUT-037"], 1)
        self.assertEqual(rec["mutatedText"], "limit 17 cycles 5")
        self.assertEqual(rec["validity"], "UNRESOLVED")
        self.assertEqual(mutation.mutate(dict(text=text, nodes=nodes), "MUT-031", 1)["validity"], "NOT_APPLICABLE")

    def test_review_and_blind_package(self):
        text = "limit 16"
        case = dict(seriesId="family", partition="DEV", objects=[dict(id="R1")])
        nodes = [dict(id="a", kind="boundary", fields=dict(value=16),
                      spans=dict(value=dict(start=6, end=8, text="16")))]
        with tempfile.TemporaryDirectory() as tmp, patch.object(workbench, "source", return_value=(case, text)):
            def call(op, actor="author", **p):
                return workbench.action(Path(tmp), op, actor, "test", p)
            plan = dict(draftId="gold", caseId="case", operators=["MUT-023"], nodes=nodes)
            pv = call("mutation-plan", **plan)
            pid = call("mutation-plan", **plan, previewDigest=pv["previewDigest"])["planId"]
            call("mutation-step", planId=pid)
            row = call("mutation-page", planId=pid)["items"][0]["record"]
            mid = row["mutationId"]
            review = dict(planId=pid, mutationId=mid, validity="VALID", detectability="DETECTABLE",
                          basis="境界値の変更を確認", expectedFindingRefs=["R1"])
            with self.assertRaises(ValueError):
                call("mutation-review-preview", **review)
            pv = call("mutation-review-preview", "reviewer", **review)
            call("mutation-review", "reviewer", **review, previewDigest=pv["previewDigest"])
            pkg = call("mutation-blind-set", planId=pid, mutationIds=[mid])["packages"]
            self.assertEqual(len(pkg), 2)
            self.assertTrue(all(set(p) == {"packageId", "text"} for p in pkg))
            self.assertEqual(call("mutation-score", planId=pid)["score"]["denominator"], 1)


if __name__ == "__main__":
    unittest.main()
