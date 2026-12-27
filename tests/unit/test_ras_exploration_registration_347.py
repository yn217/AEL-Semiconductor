"""#347 RAS exploration registration and scope boundaries."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.analysis.ras_exploration_registration import plan_ras_scope

PROTECTION = dict(id="PROT-1", profileId="P1", snapshotId="S1", dataBits=64, checkBits=8,
                  guaranteedCorrection=1, guaranteedDetection=2)
OBLIGATION = dict(id="OB-1", profileId="P1", snapshotId="S1", candidateRefs=["RAS-weight-1-data-read"])


def plan(**kwargs):
    return plan_ras_scope("T1", PROTECTION, profile="P1", snapshot="S1", spec_version="V1", **kwargs)


class RasRegistrationTests(unittest.TestCase):
    def test_obligation_mapping_does_not_remove_unexplored_candidate(self):
        result = plan(obligations=[OBLIGATION], page_size=2)
        rows = {r["candidateId"]: r for r in result["rows"]}
        candidate = rows["RAS-weight-1-data-read"]
        self.assertEqual(candidate["obligationRefs"], ["OB-1"])
        self.assertFalse(candidate["verified"])
        mapping = {r["candidateRef"]: r for r in result["mapping"]}
        self.assertEqual(mapping["RAS-weight-1-data-read"]["state"], "not_explored")
        self.assertEqual(mapping["RAS-weight-1-data-read"]["axes"]["execution"], "not_recorded")
        self.assertFalse(result["cursor"]["exhausted"])

    def test_weight_sites_operations_and_other_axes(self):
        result = plan()
        rows = {r["candidateId"]: r for r in result["interactions"]}
        for weight in ("0", "1", "2", "3+"):
            for op in ("read", "write"):
                self.assertIn(f"RAS-weight-{weight}-data-{op}", rows)
        for weight in ("1", "2", "3+"):
            self.assertIn(f"RAS-weight-{weight}-check-read", rows)
        self.assertIn("RAS-scrub_write-same-line", rows)
        self.assertIn("RAS-reset_power-power_restore", rows)
        self.assertIn("RAS-notification_mask-masked", rows)
        mapping = {r["candidateRef"]: r for r in result["mapping"]}
        self.assertEqual(mapping["RAS-weight-3+-data-read"]["state"], "unknown")
        self.assertEqual(mapping["RAS-scrub_write-same-line"]["state"], "unknown")

    def test_only_scoped_exploration_removes_a_defined_candidate(self):
        cid = "RAS-weight-1-data-read"
        current = dict(profile="P1", snapshot="S1", specVersion="V1", evidenceRef="EXP-1")
        result = plan(obligations=[OBLIGATION], explored={cid: current})
        self.assertNotIn(cid, result["registrations"])
        stale = plan(obligations=[OBLIGATION], explored={cid: dict(current, snapshot="S0")})
        self.assertIn(cid, stale["registrations"])
        mapped = next(r for r in stale["mapping"] if r["candidateRef"] == cid)
        self.assertEqual(mapped["explorationEvidence"], "stale")
        unbound = plan(explored={cid: dict(profile="P1", snapshot="S1", specVersion="V1")})
        self.assertIn(cid, unbound["registrations"])

    def test_exclusion_and_scope_are_explicit(self):
        cid = "RAS-weight-2-check-write"
        result = plan(exclusions=[dict(candidateRef=cid, reason="no write port", anchorRef="A-1")],
                      obligations=[dict(OBLIGATION, profileId="P2")])
        state = next(r for r in result["mapping"] if r["candidateRef"] == cid)
        self.assertEqual(state["state"], "not_applicable")
        self.assertNotIn(cid, result["registrations"])
        self.assertEqual(result["rejected"], [dict(id="OB-1", reason="obligation_scope_mismatch")])
        with self.assertRaises(ValueError):
            plan(exclusions=[dict(candidateRef=cid, reason="no write port")])
        with self.assertRaises(ValueError):
            plan_ras_scope("T1", PROTECTION, profile="P2", snapshot="S1", spec_version="V1")

    def test_cursor_rejects_changed_protection(self):
        first = plan(page_size=2)
        second = plan(page_size=2, cursor=first["cursor"])
        self.assertEqual(second["queue"][0]["ordinal"], "2")
        with self.assertRaises(ValueError):
            plan_ras_scope("T1", dict(PROTECTION, guaranteedCorrection=0), profile="P1", snapshot="S1",
                           spec_version="V1", cursor=first["cursor"])
