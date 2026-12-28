from types import SimpleNamespace
from datetime import datetime, timezone
import unittest
from sael.verification.verification_waiver_view import _evaluation

class WaiverEvidenceScopeTest(unittest.TestCase):
    def test_foreign_or_deprecated_evidence_cannot_exclude(self):
        model = SimpleNamespace(profile="P", records={"T": dict(id="T", kind="VerificationObligation", ruleId="R"),
            "E": dict(id="E", kind="EvidenceRun", profileId="Q")}, diagnostics=[])
        waiver = dict(id="W", targetId="T", ruleId="R", profileId="P", targetDigest="D",
            reviewedAt="2026-01-01T00:00:00Z", expiresAt="2027-01-01T00:00:00Z",
            extensions=dict(risk=dict(category="not_applicable", evidenceRefs=["E"])))
        args = (datetime(2026, 6, 1, tzinfo=timezone.utc), dict(reviewState="approved"), {"T": "D"})
        self.assertEqual(_evaluation(model, waiver, *args), "stale")
        model.records["E"] = dict(id="E", kind="EvidenceRun", profileId="P", lifecycle="deprecated")
        self.assertEqual(_evaluation(model, waiver, *args), "stale")
        model.records["E"] = dict(id="E", kind="EvidenceRun", profileId="P")
        self.assertEqual(_evaluation(model, waiver, *args), "effective")
