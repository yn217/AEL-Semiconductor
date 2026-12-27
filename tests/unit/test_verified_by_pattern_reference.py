from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import model_loader


class VerifiedByPatternReferenceTest(unittest.TestCase):
    def check_link(self, requirements):
        records = {
            "REQ-1": dict(id="REQ-1", kind="Requirement", lifecycle="draft",
                          applicability=dict(profiles=["default"])),
            "VP-1": dict(id="VP-1", kind="VerificationPattern", lifecycle="draft",
                         profiles=["default"], requirements=requirements),
        }
        diagnostics = []
        model = SimpleNamespace(
            records=records, profile="default", valid_traces=set(), diagnostics=diagnostics,
            ref=lambda owner, target, **kw: records.get(target),
            report=lambda *args, **kw: diagnostics.append(args),
        )
        trace = dict(id="TR-1", relation="verified_by", scope=["default"], origin="human",
                     lifecycle="draft", anchors=[], **{"from": {"id": "REQ-1"}, "to": {"id": "VP-1"}})
        model_loader.Model.check_trace(model, trace)
        return model

    def test_matching_requirement_is_valid(self):
        model = self.check_link(["REQ-1", "REQ-2"])
        self.assertEqual(model.diagnostics, [])
        self.assertEqual(model.valid_traces, {"TR-1"})

    def test_unrelated_pattern_cannot_satisfy_requirement(self):
        model = self.check_link(["REQ-2"])
        self.assertEqual(model.diagnostics[0][0], "TRC-002")
        self.assertEqual(model.valid_traces, set())


if __name__ == "__main__":
    unittest.main()
