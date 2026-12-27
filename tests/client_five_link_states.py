"""#59 / PRD-008: client-side matrix (viewer/features/trace-graph/matrix-data.js) over the five-state fixture of test_five_link_states_http."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import serve
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[1] / "tests"))
from integration import test_five_link_states_http as five

SCRIPT = """
import {matrixQuery} from %s
import fs from 'node:fs'
const snap = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'))
const page = matrixQuery(snap.records, snap.profileId || 'default')({term: '', flag: '', start: 0, size: 10000, ticket: 1})
console.log(JSON.stringify(page.items.map(r => ({req: r.req.id, flags: [...r.flags], rtl: r.counts.get('rtl') || 0}))))
"""


class ClientFiveLinkStates(five.FiveLinkStates):
    def client_rows(self):
        payload = json.dumps(dict(profileId=self.model.profile, records=list(serve.display_records(self.model)))).encode()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        snapshot = Path(directory.name) / "snapshot.json"
        snapshot.write_bytes(payload)
        script = Path(directory.name) / "run.mjs"
        script.write_text(SCRIPT % json.dumps((ROOT / "viewer" / "features/trace-graph/matrix-data.js").as_uri()), "utf8")
        out = subprocess.run(["node", str(script), str(snapshot)], capture_output=True, text=True, encoding="utf-8")
        if out.returncode:
            raise RuntimeError(out.stderr)
        return json.loads(out.stdout)

    def test_client_rows(self):
        rows = self.client_rows()
        seen = set()
        for row in rows:
            requirement = row["req"]
            if requirement not in (five.APPROVED, five.STALE, five.CANDIDATE, five.UNREGISTERED, five.MISSING):
                continue
            seen.add(requirement)
            with self.subTest(requirement=requirement):
                self.assertEqual("範囲未解決" in row["flags"], requirement == five.MISSING, row["flags"])
                self.assertEqual("RTL 不足" in row["flags"], requirement != five.APPROVED, row["flags"])
                self.assertEqual(bool(row["rtl"]), requirement == five.APPROVED, row)
                self.assertNotIn("FAIL 記録", row["flags"])
        self.assertEqual(seen, {five.APPROVED, five.STALE, five.CANDIDATE, five.UNREGISTERED, five.MISSING})


if __name__ == "__main__":
    unittest.main(argv=["x", "ClientFiveLinkStates.test_client_rows"])  # parent HTTP test is run by its own file
