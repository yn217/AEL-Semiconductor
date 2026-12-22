import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import soc_evaluation_fixture as fx

M = dict(fixtureId="soc_eval", version="0.1", stage="M5", profileRefs=["p1"], artifactDigests={}, oracleRefs=["O1"],
         mutationRefs=[], executionStatus="not_run")
O = dict(id="O1", targetRefs=["t"], initialState={}, stimuli=["s"], expectedObservations=["e"], allowedOutcomes=["pass"],
         sourceAnchors=["a"], reviewRefs=["r"])


def codes(findings):
    return [f["code"] for f in findings]


class Fixture(unittest.TestCase):
    def test_manifest_ok_and_missing(self):
        self.assertEqual(fx.check_manifest(M, dict(functional=[O])), [])
        bad = {k: v for k, v in M.items() if k != "stage"}
        self.assertIn("MISSING_FIELD", codes(fx.check_manifest(bad)))
        self.assertEqual(codes(fx.check_manifest(None)), ["BAD_MANIFEST"])

    def test_status_never_success(self):
        for s in fx.EXECUTION_STATUS:
            self.assertEqual(fx.execution_status(s), s)
        self.assertEqual(fx.execution_status("pass"), "unknown")
        self.assertIn("UNKNOWN_EXECUTION_STATUS", codes(fx.check_manifest(dict(M, executionStatus="pass"))))

    def test_oracle_kinds_separate(self):
        self.assertIn("ORACLE_KIND_MIXED", codes(fx.check_manifest(M, dict(functional=[O], trace_span=[O]))))
        self.assertIn("UNRESOLVED_ORACLE_REF", codes(fx.check_manifest(M, dict(functional=[]))))
        self.assertIn("UNKNOWN_ORACLE_KIND", codes(fx.check_manifest(M, dict(other=[]))))

    def test_oracle_readiness(self):
        self.assertEqual(fx.check_oracle(O)["readiness"], "ready")
        self.assertEqual(fx.check_oracle(dict(O, reviewRefs=[]))["readiness"], "unreviewed")
        r = fx.check_oracle(dict(O, sourceAnchors=[]))
        self.assertEqual((r["readiness"], codes(r["findings"])), ("unknown", ["EMPTY_FIELD"]))
        self.assertEqual(fx.check_oracle(None)["readiness"], "unknown")

    def test_profile_mix_rejected(self):
        self.assertEqual(fx.check_compatible(M, dict(M, profileRefs=["p2"]))["status"], "rejected")
        self.assertEqual(fx.check_compatible(M, M)["status"], "compatible")
        self.assertEqual(fx.check_compatible(dict(M, profileRefs=[]), M)["status"], "unknown")

    def test_inventory(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "specs").mkdir()
            r = fx.inventory(d)
            self.assertEqual(r["status"], "incomplete")
            self.assertNotIn("specs", r["missing"])
            self.assertIn("verif/uvm", r["missing"])
            self.assertFalse((Path(d) / "rtl").exists())

    def test_models(self):
        q = fx.AbstractQueue(1)
        self.assertEqual((q.push(1), q.push(2), q.pop(), q.pop()), ("ok", "overflow", ("ok", 1), ("underflow", None)))
        t = fx.TransactionTable()
        t.request(1, "a")
        t.request(1, "b")
        self.assertEqual((t.respond(1, "b"), t.respond(1, "a"), t.respond(2, "x")),
                         ("order_violation", "ok", "unexpected_response"))
        c = fx.CreditLedger(1)
        self.assertEqual((c.consume(), c.consume(), c.release(2), c.leaked()), ("ok", "no_credit", "over_release", 1))
        m = fx.MshrWaiterTable(1)
        self.assertEqual((m.miss(1, "a"), m.miss(1, "b"), m.miss(2, "c")), ("allocated", "merged", "full"))
        self.assertEqual(m.fill(1), ["a", "b"])
        with self.assertRaises(ValueError):
            fx.AbstractQueue(0)

    def test_independent_of_rtl(self):
        src = Path(fx.__file__).read_text(encoding="utf-8")
        self.assertNotIn("sv_adapter", src)
        self.assertNotIn("import examples", src)


if __name__ == "__main__":
    unittest.main()
