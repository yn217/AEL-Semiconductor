"""#60 / UIA-07: on one project holding PASS, FAIL, not run, stale PASS and DEMO at once, the browser matrix and the
server's MatrixIndex must flag the same rows."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader
from matrix_index import MatrixIndex
from serve import display_records
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration.test_matrix_mixed_states_http import build, PASS_OB, NOTRUN_OB
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_offline_diagnostics_matrix import MATRIX_JS

MATRIX_MODULE = ROOT / "viewer/features/trace-graph/matrix-data.js"
SIX_STATES_JS = """
import { pathToFileURL } from 'node:url'
const [, , moduleFile, dataFile] = process.argv
const {readFileSync} = await import('node:fs')
const {records, profile} = JSON.parse(readFileSync(dataFile, 'utf8'))
const {matrixQuery} = await import(pathToFileURL(moduleFile).href)
const page = matrixQuery(records, profile)({term: '', start: 0, size: 100, ticket: 1})
console.log(JSON.stringify(page.items.map(row => ({req: row.req.id, ob: row.ob?.id || null,
  flags: [...row.flags], observations: row.observations}))))
"""


def browser_flags(node, directory, records, profile):
    script = Path(directory) / "matrix-parity.mjs"
    script.write_text(MATRIX_JS, "utf8")
    data = Path(directory) / "parity-snapshot.json"
    data.write_text(json.dumps({"records": records, "profileId": profile}), "utf8")
    page = json.loads(subprocess.run([node, str(script), str(MATRIX_MODULE), str(data)], check=True,
                                     capture_output=True, encoding="utf-8", timeout=60).stdout)
    return page, {(item["req"], item["ob"]): set(item["flags"]) for item in page["items"]}


class StateParity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        project = build(self.temp.name)
        model = model_loader.load(project)
        self.assertFalse(model.fatal)
        self.profile = model.profile
        self.records = json.loads(json.dumps(list(display_records(model))))

    def test_browser_and_server_flag_the_same_rows(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        server_page = MatrixIndex(self.records, self.profile).page(size=100)
        server = {(row["req"]["id"], row["ob"] and row["ob"]["id"]): set(row["flags"]) for row in server_page["items"]}
        browser_page, browser = browser_flags(node, self.temp.name, self.records, self.profile)
        self.assertEqual(server_page["total"], browser_page["total"])
        self.assertEqual(server, browser)
        self.assertEqual(server_page["summary"], browser_page["summary"])

    def test_checkpoint_evidence_requires_one_resolved_result(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        profile = "default"
        records = [dict(kind="Artifact", id="LOG", artifactKind="log"),
                   dict(kind="Component", id="NOT-LOG")]
        cases = {
            "PASS": [("pass", "LOG", "current")],
            "FAIL": [("fail", "LOG", "current")],
            "UNKNOWN": [("inconclusive", "LOG", "current")],
            "DUP": [("pass", "LOG", "current"), ("pass", "LOG", "current")],
            "WRONG": [("pass", "NOT-LOG", "current")],
            "STALE": [("pass", "LOG", "stale")],
        }
        for name, results in cases.items():
            req, ob, pattern = "R-" + name, "O-" + name, "P-" + name
            records.extend([
                dict(kind="Requirement", id=req, title=req, statement=req, verificationScope="leaf",
                     applicability=dict(profiles=[profile]), acceptance=[dict(id="AC", expected="value")],
                     requiredRelations=[]),
                dict(kind="VerificationObligation", id=ob, profileId=profile, requirementId=req,
                     acceptanceId="AC", applicability="applicable"),
                dict(kind="VerificationPattern", id=pattern, profiles=[profile],
                     expected=[dict(id="CP", obligationRefs=[ob], expected="value")]),
            ])
            for i, (status, artifact, freshness) in enumerate(results):
                rid = "RUN-" + name + "-" + str(i)
                records.append(dict(kind="EvidenceRun", id=rid, runId=rid, profileId=profile,
                    provenance="tool", freshness=freshness, results=[dict(patternId=pattern,
                    checkpointId="CP", status=status, artifactId=artifact, reason="recorded")]))
        server = {(r["req"]["id"], r["ob"] and r["ob"]["id"]): set(r["flags"])
                  for r in MatrixIndex(records, profile).page(size=100)["items"]}
        _, browser = browser_flags(node, self.temp.name, records, profile)
        self.assertEqual(server, browser)
        for name in cases:
            flags = server[("R-" + name, "O-" + name)]
            self.assertEqual("証跡不足" in flags, name not in ("PASS", "FAIL"), name)

    def test_not_run_beside_stale_pass_and_demo_is_unexecuted_on_both_sides(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        server = {row["ob"]["id"]: set(row["flags"]) for row in
                  MatrixIndex(self.records, self.profile).page(size=100)["items"] if row["ob"]}
        _, browser = browser_flags(node, self.temp.name, self.records, self.profile)
        browser = {ob: flags for (_, ob), flags in browser.items() if ob}
        for side, rows in (("server", server), ("browser", browser)):
            with self.subTest(side=side):
                self.assertIn("未実施", rows[NOTRUN_OB])
                self.assertIn("DEMO", rows[NOTRUN_OB])
                self.assertNotIn("未実施", rows[PASS_OB])

    def test_six_states_on_one_matrix_stay_distinct_in_browser(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        profile = "default"
        def requirement(rid, ac):
            return dict(kind="Requirement", id=rid, title=rid, statement=rid, verificationScope="leaf",
                        applicability=dict(profiles=[profile]), acceptance=[dict(id=ac, expected="expected")],
                        requiredRelations=[])
        def obligation(oid, rid, ac):
            return dict(kind="VerificationObligation", id=oid, profileId=profile, requirementId=rid, acceptanceId=ac,
                        applicability="applicable", viewpoint="functional", condition="c", reason="r")
        def pattern(pid, oid):
            return dict(kind="VerificationPattern", id=pid, profiles=[profile], expected=[dict(id="CP-1", obligationRefs=[oid])])
        def run(rid, pid, status, freshness, provenance="tool"):
            return dict(kind="EvidenceRun", id=rid, runId=rid, profileId=profile, provenance=provenance,
                        freshness=freshness, results=[dict(patternId=pid, checkpointId="CP-1", status=status, reason="r")])
        records = [
            requirement("REQ-CAND", "AC-1"), obligation("OB-CAND", "REQ-CAND", "AC-1"), pattern("VP-CAND", "OB-CAND"),
            {"kind": "Trace", "id": "TR-CAND", "from": {"id": "REQ-CAND"}, "to": {"id": "VP-CAND"},
             "relation": "verified_by", "reviewState": "candidate", "scope": [profile], "anchors": []},
            requirement("REQ-MISS", "AC-2"),
            requirement("REQ-NR", "AC-3"), obligation("OB-NR", "REQ-NR", "AC-3"), pattern("VP-NR", "OB-NR"),
            run("RUN-NR", "VP-NR", "not_run", "current"),
            requirement("REQ-FAIL", "AC-4"), obligation("OB-FAIL", "REQ-FAIL", "AC-4"), pattern("VP-FAIL", "OB-FAIL"),
            run("RUN-FAIL", "VP-FAIL", "fail", "current"),
            requirement("REQ-OLD", "AC-5"), obligation("OB-OLD", "REQ-OLD", "AC-5"), pattern("VP-OLD", "OB-OLD"),
            run("RUN-OLD", "VP-OLD", "pass", "stale"),
            requirement("REQ-DEMO", "AC-6"), obligation("OB-DEMO", "REQ-DEMO", "AC-6"), pattern("VP-DEMO", "OB-DEMO"),
            run("RUN-DEMO", "VP-DEMO", "pass", "current", "synthetic"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "six-states.mjs"
            script.write_text(SIX_STATES_JS, "utf8")
            data = Path(directory) / "six-states.json"
            data.write_text(json.dumps({"records": records, "profile": profile}), "utf8")
            done = subprocess.run([node, str(script), str(MATRIX_MODULE), str(data)], check=True,
                                  capture_output=True, encoding="utf-8", timeout=60)
        rows = {row["ob"] or row["req"]: row for row in json.loads(done.stdout)}
        self.assertIn("パターン候補のみ", rows["OB-CAND"]["flags"])
        self.assertIn("未実施", rows["OB-CAND"]["flags"])
        self.assertIn("義務未登録", rows["REQ-MISS"]["flags"])
        self.assertIn("未実施", rows["OB-NR"]["flags"])
        self.assertIn("FAIL 記録", rows["OB-FAIL"]["flags"])
        self.assertNotIn("未実施", rows["OB-FAIL"]["flags"])
        self.assertIn("未実施", rows["OB-OLD"]["flags"])
        self.assertIn("stale PASS", rows["OB-OLD"]["observations"])
        self.assertIn("DEMO", rows["OB-DEMO"]["flags"])
        for name in ("OB-CAND", "OB-NR", "OB-OLD"):
            self.assertNotIn("FAIL 記録", rows[name]["flags"], name)
        self.assertNotIn("DEMO", rows["OB-OLD"]["flags"])


if __name__ == "__main__":
    unittest.main()
