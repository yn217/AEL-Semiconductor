from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import configuration_contract as cfg


class FindingAnchorsTest(unittest.TestCase):
    def test_findings_keep_explicit_source_anchors(self):
        p = dict(id="P-W", profileId="P1", typeRef="T-UINT", legalDomain=dict(type="unknown"),
                 defaultValue=dict(type="unknown"), dependencyRefs=[], derivedExprRef=None,
                 sourceAnchorRefs=["A-SPEC", "A-RTL"])
        c = dict(id="C-MIN", profileId="P1", reason="minimum", sourceAnchorRefs=["A-C"])
        result = cfg.profile_report("P1", [p], [c], [])
        self.assertEqual([r["anchorRefs"] for r in result["findings"]], [["A-SPEC", "A-RTL"], ["A-C"]])
