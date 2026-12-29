import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from decision_table import DecisionTablePreview
from unit.test_decision_table import fifo_table

SCRIPT = """
import {collectDecisionMatrix} from %s
import {createEvaluationRun} from %s
let raw=''; for await (const chunk of process.stdin) raw+=chunk
const pages=JSON.parse(raw), run=createEvaluationRun(), stop=new AbortController()
const id=run.begin(pages['0'].total), progress=[]
let release, entered
const waiting=new Promise(r=>entered=r)
const pending=collectDecisionMatrix(async cursor=>{
  if(cursor===100n){entered();return await new Promise(r=>release=r)}
  return pages[String(cursor)]
},{rowAxis:'scenario',colAxis:'rd_en',outputId:'rd_accept',signal:new AbortController().signal,
   stopSignal:stop.signal,onProgress:(end,total)=>{run.record(id,end);progress.push(String(end))}})
await waiting
run.stop(id);stop.abort()
const result=await pending
release(pages['100'])
await Promise.resolve()
const snap=run.snapshot()
process.stdout.write(JSON.stringify({progress,stopped:result.stopped,scanned:String(result.scanned),
 total:String(snap.total),evaluated:String(snap.evaluated),remaining:String(snap.unevaluated),
 lateAccepted:run.record(id,200n),count:[...result.cells.values()].reduce((n,c)=>n+c.count,0)}))
"""

@unittest.skipUnless(shutil.which("node"), "node is required")
class RealMatrixStopTest(unittest.TestCase):
    def test_stop_preserves_scanned_range_and_ignores_late_real_page(self):
        table = fifo_table()
        table["axes"].append(dict(id="scenario", partitions=[dict(id=f"s{i}") for i in range(9)]))
        preview = DecisionTablePreview(table, verified_rule_ids=[r["id"] for r in table["rules"]])
        pages = {str(i): preview.page(i, 100) for i in (0, 100)}
        script = SCRIPT % tuple(json.dumps((ROOT / p).as_uri()) for p in (
            "viewer/features/decision-table/decision-preview.mjs",
            "viewer/features/decision-table/decision-coverage.mjs"))
        done = subprocess.run(["node", "--input-type=module", "-e", script], input=json.dumps(pages),
                              text=True, capture_output=True, check=True, encoding="utf8")
        result = json.loads(done.stdout)
        self.assertEqual(result, dict(progress=["100"], stopped=True, scanned="100", total="216",
                                      evaluated="100", remaining="116", lateAccepted=False, count=100))

if __name__ == "__main__":
    unittest.main()
