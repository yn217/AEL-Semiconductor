import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import project_rule_scope as prs

CASES = json.loads((ROOT / "tests/contracts/project-rule-acceptance-vectors.json").read_text("utf8"))["cases"]
NOW = "2030-01-01T00:00:00Z"


def pack(rev, digest, **kw):
    return dict(packId="team.fifo", revision=rev, digest=digest, project="P1", state="approved", **kw)


class Vectors(unittest.TestCase):
    def test_vectors(self):
        n = 0
        for c in CASES:
            i, e = c["input"], c["expected"]
            if c["kind"] == "selector":
                r = prs.select_targets(i["profile"], i["instances"], i["allowedProfile"], i["instance"])
                if "targets" in e:
                    self.assertEqual(r["targets"], e["targets"], c["id"])
                if "status" in e:
                    self.assertEqual(r["status"], e["status"], c["id"])
            elif c["kind"] == "override":
                self.assertEqual(prs.check_override(i["locked"], i["parentDigest"], i["overrideParentDigest"],
                                                    i["approved"], i["subset"]), e["status"], c["id"])
            elif c["kind"] == "waiver":
                s = {"k": 1}
                w = {"approved": i["approved"], "scope": s if i["sameScope"] else {"k": 2}, "expiry": i["expiry"]}
                st = prs.waiver_state(w, s, i["checkedAt"])
                self.assertEqual((i["assessment"], st, prs.gate(i["assessment"], st)),
                                 (e["assessment"], e["waiverState"], e["gate"]), c["id"])
            elif c["kind"] == "freshness":
                self.assertEqual(prs.freshness(i["old"], i["current"])["freshness"], e["freshness"], c["id"])
            else:
                continue
            n += 1
        self.assertEqual(n, 8)


class Resolve(unittest.TestCase):
    def test_versions_and_projects(self):
        packs = [pack(1, "d1"), pack(2, "d2"), dict(pack(2, "d2"), project="P2")]
        r = prs.resolve_packs(packs, {"team.fifo": "d2"}, "P1", "A", NOW)
        self.assertEqual([x["status"] for x in r], ["version_mismatch", "applied", "out_of_scope"])

    def test_unadopted_and_unapproved(self):
        r = prs.resolve_packs([pack(1, "d1"), dict(pack(2, "d2"), state="draft")], {}, "P1", "A", NOW)
        self.assertEqual([x["status"] for x in r], ["not_adopted", "not_approved"])

    def test_waiver_scope_and_expiry(self):
        s = {"project": "P1", "profile": "A", "digest": "d1"}
        w = dict(approved=True, scope=s, expiry="2030-06-01T00:00:00Z")
        ad = {"team.fifo": "d1"}
        r = prs.resolve_packs([pack(1, "d1", waiver=w)], ad, "P1", "A", NOW)
        self.assertEqual(r[0]["waiverState"], "active")
        r = prs.resolve_packs([pack(1, "d1", waiver=w)], ad, "P1", "B", NOW)
        self.assertEqual(r[0]["waiverState"], "scope_mismatch")
        r = prs.resolve_packs([pack(1, "d1", waiver=w)], ad, "P1", "A", "2030-06-01T00:00:00Z")
        self.assertEqual(r[0]["waiverState"], "expired")
        with self.assertRaises(ValueError):
            prs.waiver_state(w, s, "2030-01-01T00:00:00")


class MissingEvidenceTest(unittest.TestCase):
    def test_missing_identity_and_truthy_approvals_do_not_pass(self):
        self.assertEqual(prs.freshness({}, {})["freshness"], "stale")
        self.assertEqual(prs.waiver_state({"approved": "false"}, {}, NOW), "none")
        self.assertEqual(prs.check_override(False, "a", "a", "false", True), "override_unapproved")


if __name__ == "__main__":
    unittest.main()
