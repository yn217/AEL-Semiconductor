"""soc_eval manifest checks (REM-051); temporary fixtures for negative cases."""
import copy, json, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import soc_eval_manifest as sm


def real():
    return json.loads(sm.MANIFEST.read_text(encoding="utf-8"))


class Manifest(unittest.TestCase):
    def test_rejects_paths_outside_project_before_reading(self):
        with tempfile.TemporaryDirectory() as d:
            m = real()
            m['artifactDigests'] = {'../outside': 'sha256:bad', '/outside': 'sha256:bad'}
            m['oracleRefs'] = [dict(id='X', specDigests={'../secret': 'sha256:bad'})]
            findings = sm.check(m, d)
            self.assertIn(('artifact.invalid_path', '../outside'), findings)
            self.assertIn(('artifact.invalid_path', '/outside'), findings)
            self.assertIn(('oracle.invalid_path', '../secret'), findings)

    def test_real_manifest_pinned(self):
        self.assertEqual(sm.check(real()), [])

    def test_real_manifest_not_claiming_results(self):
        m = real()
        self.assertEqual(m["executionStatus"], "not_run")
        self.assertTrue(all(o["status"] == "not_implemented" for o in m["oracleRefs"]))
        self.assertTrue(all(x["status"] == "not_implemented" for x in m["mutationRefs"]))
        self.assertEqual({x["id"] for x in m["mutationRefs"]},
                         {"MUT-WIDTH", "MUT-RESET-ORDER", "MUT-CREDIT-LEAK",
                          "MUT-ORDER-VIOLATION", "MUT-SPEC-GAP", "MUT-STALE-EVIDENCE"})

    def test_bridge_contract_records_open_and_conflict(self):
        t = (ROOT / "examples/soc_eval/specs/bridge-contract.md").read_text(encoding="utf-8")
        for k in ("BR-WIDTH", "BR-L2-WRITE", "矛盾", "credit", "reset", "順序"):
            self.assertIn(k, t)

    def test_digest_mismatch_and_missing(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.md").write_text("x\n")
            m = real()
            m["artifactDigests"] = {"a.md": sm.digest(Path(d) / "a.md"), "b.md": "sha256:0"}
            m["oracleRefs"] = [{"id": "o", "status": "not_implemented", "specDigests": {"a.md": "sha256:bad"}}]
            r = {f[0] for f in sm.check(m, d)}
            self.assertEqual(r, {"artifact.missing", "oracle.spec_digest_mismatch", "oracle.unpinned"})
            (Path(d) / "a.md").write_text("y\n")
            self.assertIn(("artifact.digest_mismatch", "a.md"), sm.check(m, d))

    def test_unlisted_artifact_and_unpinned_oracle(self):
        with tempfile.TemporaryDirectory() as d:
            soc = Path(d) / "examples" / "soc_eval"
            (soc / "oracles").mkdir(parents=True)
            (soc / "oracles" / "ORC-X.json").write_text("{}\n")
            m = {"fixtureId": "f", "version": "v", "stage": "s", "profileRefs": [],
                 "artifactDigests": {}, "mutationRefs": [], "executionStatus": "not_run",
                 "oracleRefs": [{"id": "ORC-X", "status": "not_implemented"}]}
            self.assertEqual(set(sm.check(m, d)),
                             {("artifact.unlisted", "examples/soc_eval/oracles/ORC-X.json"),
                              ("oracle.unpinned", "ORC-X")})
            m["artifactDigests"] = {"examples/soc_eval/oracles/ORC-X.json": sm.digest(soc / "oracles" / "ORC-X.json")}
            self.assertEqual(sm.check(m, d), [])

    def test_crlf_insensitive(self):
        with tempfile.TemporaryDirectory() as d:
            a = Path(d) / "a"; a.write_bytes(b"x\r\ny\r\n"); h = sm.digest(a)
            a.write_bytes(b"x\ny\n"); self.assertEqual(h, sm.digest(a))

    def test_unbacked_pass_rejected(self):
        m = copy.deepcopy(real())
        m["oracleRefs"][0]["status"] = "pass"
        m["mutationRefs"][0]["status"] = "pass"
        m["executionStatus"] = "pass"
        r = {f[0] for f in sm.check(m)}
        self.assertEqual(r, {"oracle.unbacked_status", "mutation.unbacked_status",
                             "manifest.unbacked_execution"})

    def test_missing_field(self):
        m = real(); del m["mutationRefs"]
        self.assertIn(("manifest.missing_field", "mutationRefs"), sm.check(m))


if __name__ == "__main__":
    unittest.main()
