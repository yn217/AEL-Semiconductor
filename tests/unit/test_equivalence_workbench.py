import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from sael.verification.equivalence_workbench import page


def pattern(pid, **kw):
    return dict(dict(id=pid, title=pid, profiles=["P"], lifecycle="draft", revision=1,
                     requirements=["REQ"], preconditions=[], stimulus=[dict(id="S", event="edge",
                     action="write", repeat=1)], expected=[dict(id="E", stimulusRef="S",
                     timing="next", expected="hold", observables=["count"], obligationRefs=["OB"])]), **kw)


def signature():
    return dict(profileId="P", scopeRef="SCOPE", preconditionRefs=[], stimulusSequence=["write"],
                temporalRelations=[], resourceRelations=[], expectedChecks=[dict(id="E", time="next",
                observationRef="count", expected="hold")], obligationRefs=["OB"], semanticVersion="v1")


class EquivalenceWorkbenchTests(unittest.TestCase):
    def test_current_records_and_explicit_signatures_are_required(self):
        with TemporaryDirectory() as tmp:
            model = SimpleNamespace(root=Path(tmp).resolve(), snapshot_id="S", profile="P",
                                    records={"REQ": dict(sourceAnchors=["A"]), "A": dict(kind="Anchor")},
                                    by_kind={"VerificationPattern": [pattern("L"), pattern("R"),
                                             pattern("OTHER", profiles=["Q"])]})
            self.assertEqual(page(model)["total"], 2)
            first = page(model, left="L", right="R")
            self.assertEqual(first["comparison"]["classification"], "unknown")
            self.assertEqual(first["left"]["anchors"], ["A"])
            path = model.root / ".sael-workbench" / "verification-signatures.json"
            path.parent.mkdir()
            entries = {side: dict(recordDigest=first[side]["recordDigest"], signature=signature())
                       for side in ("left", "right")}
            data = dict(snapshotId="S", profileId="P", signatures={"L": entries["left"], "R": entries["right"]})
            path.write_text(json.dumps(data), encoding="utf-8")
            compared = page(model, left="L", right="R")
            self.assertEqual(compared["comparison"]["classification"], "exact")
            self.assertEqual(compared["comparison"]["review"]["state"], "pending_review")
            self.assertFalse(compared["mergeAvailable"])
            data["signatures"]["R"]["recordDigest"] = "old"
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(page(model, left="L", right="R")["comparison"]["classification"], "unknown")
            data["snapshotId"] = "old"
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(page(model, left="L", right="R")["comparison"]["classification"], "unknown")
            with self.assertRaises(ValueError):
                page(model, left="L", right="OTHER")


if __name__ == "__main__":
    unittest.main()
