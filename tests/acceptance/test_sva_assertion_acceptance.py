"""docs/59 acceptance (V59-AT-01..05, SVA-D01..06). Oracles are written from the spec text,
not copied from implementation output. Viewer logic (viewer/features/waveform/sva-assertion.mjs) is driven via node."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import sva_adapter as sva
import sva_assertion as timing

FIXTURE = (ROOT / "tests" / "fixtures" / "sva_example.sv").read_bytes()
JS = """import {attemptState,createSelection,expectedTiming} from %r
const req=JSON.parse(await new Promise(r=>{let s='';process.stdin.on('data',d=>s+=d);process.stdin.on('end',()=>r(s))}))
const out=req.map(c=>{
  try{
    if(c.fn==='attemptState')return attemptState(c.arg)
    if(c.fn==='expectedTiming')return expectedTiming(c.arg)
    const sel=createSelection(c.init);const res=[]
    for(const st of c.steps){try{res.push(sel[st[0]](...st.slice(1)))}catch(e){res.push({error:String(e.message)})}}
    return {results:res,state:sel.state}
  }catch(e){return {error:String(e.message)}}})
console.log(JSON.stringify(out))
""" % (ROOT / "viewer" / "features/waveform/sva-assertion.mjs").as_uri()


def js(*calls):
    p = subprocess.run(["node", "--input-type=module", "-e", JS], input=json.dumps(calls),
                       capture_output=True, encoding="utf-8", cwd=ROOT, timeout=60)
    if p.returncode:
        raise RuntimeError(p.stderr)
    return json.loads(p.stdout)


def state(arg):
    return js(dict(fn="attemptState", arg=arg))[0]


def rows():
    return {r["name"] or r["kind"]: r for r in sva.inspect_bytes(FIXTURE)["items"]}


def edge(base, rel):
    return base + rel["consequentEdgeOffset"]


class SvaD(unittest.TestCase):
    def test_d01_overlap_vs_nonoverlap_edge(self):
        # spec oracle: antecedent at edge 5 -> |-> checks edge 5, |=> checks edge 6
        r = rows()
        same = timing.interpret(r["a_same"])["relation"]
        nxt = timing.interpret(r["p_ack"])["relation"]
        self.assertEqual((edge(5, same), edge(5, nxt)), (5, 6))
        self.assertEqual(same["antecedentShape"], "single_cycle_syntax")
        view = js(dict(fn="expectedTiming", arg=r["a_same"]), dict(fn="expectedTiming", arg=r["p_ack"]))
        self.assertEqual([v.get("offset") for v in view], [0, 1])

    def test_d01_fault_operator_swap_changes_edge(self):
        row = json.loads(json.dumps(rows()["a_same"]))
        row["components"]["implication"] = "|=>"
        self.assertEqual(edge(5, timing.interpret(row)["relation"]), 6)
        row["components"]["implication"] = "#-#"
        self.assertEqual(timing.interpret(row)["status"], "unknown")

    def test_d02_attempt0_is_not_pass(self):
        s = state(dict(attemptCount=0))
        self.assertEqual(s["state"], "no-attempt")
        self.assertNotIn(s["state"], ("nonvacuous-pass", "vacuous-only"))

    def test_d02_fault_unknown_count_is_not_attempt0(self):
        self.assertEqual(state(dict(attemptCount=None))["state"], "unknown")
        self.assertEqual(state(None)["state"], "unavailable")

    def test_d03_vacuous_only_is_not_nonvacuous(self):
        self.assertEqual(state(dict(attemptCount=3, nonvacuousPassCount=0, vacuousCount=3))["state"], "vacuous-only")
        self.assertEqual(state(dict(attemptCount=3, nonvacuousPassCount=1, vacuousCount=2))["state"],
                         "nonvacuous-pass")

    def test_d03_fault_unknown_stats_not_pass(self):
        self.assertEqual(state(dict(attemptCount=3, nonvacuousPassCount=None, vacuousCount=None))["state"],
                         "unknown")

    def test_d04_pending_kept_incomplete(self):
        s = state(dict(attemptCount=3, pendingCount=1, nonvacuousPassCount=2, vacuousCount=0))
        self.assertEqual(s["state"], "pending")
        self.assertEqual(state(dict(attemptCount=3, pendingCount=0, nonvacuousPassCount=3,
                                    vacuousCount=0))["state"], "nonvacuous-pass")

    def test_d04_fault_fail_not_hidden_by_pending(self):
        self.assertEqual(state(dict(attemptCount=3, failCount=1, pendingCount=1))["state"], "failed")

    def test_d05_assume_kind_kept_separate_in_source_interpretation(self):
        src = (b"module m(input logic clk,a,b);\n a1: assert property (@(posedge clk) a |-> b);\n"
               b" u1: assume property (@(posedge clk) a |-> b);\nendmodule\n")
        r = {x["name"]: x for x in sva.inspect_bytes(src)["items"]}
        self.assertEqual(timing.interpret(r["a1"])["kind"], "assert")
        self.assertEqual(timing.interpret(r["u1"])["kind"], "assume")

    def test_d05_attempt_result_distinguishes_assume(self):
        s = state(dict(kind="assume", attemptCount=2, failCount=1))
        self.assertEqual(s.get("kind"), "assume", "attemptState has no assert/assume discriminator (unimplemented)")

    def test_d05_kind_distinguished_and_unknown_kind_not_guessed(self):
        counts = dict(attemptCount=2, nonvacuousPassCount=2, vacuousCount=0)
        kinds = [state(dict(counts, kind=k)) for k in ("assert", "assume", "cover")]
        self.assertEqual([k["kind"] for k in kinds], ["assert", "assume", "cover"])
        self.assertEqual(len({k["label"] for k in kinds}), 3)
        for bad in (None, "bogus"):
            s = state(dict(counts, kind=bad))
            self.assertIsNone(s["kind"])
            self.assertIn("種別不明", s["label"])
        self.assertEqual(state(None)["state"], "unavailable")

    def test_d06_bind_instances_distinguished(self):
        a = dict(definitionRef="P1", bindTargetRef="u0", instanceRef="top.u0.a", profileId="p")
        b = dict(a, bindTargetRef="u1", instanceRef="top.u1.a")
        self.assertEqual(sva.validate_candidate(a), [])
        self.assertEqual(sva.validate_candidate(b), [])
        self.assertNotEqual(a["instanceRef"], b["instanceRef"])
        ev = dict(snapshotId="S", profileId="p", assertionInstanceRef="top.u1.a", attemptRef="x", time=1)
        out = js(dict(init=dict(snapshotId="S", profileId="p"),
                      steps=[["selectInstance", dict(instanceRef="top.u0.a", profileId="p")],
                             ["selectAttempt", ev]]))[0]
        self.assertEqual(out["results"][1], dict(rejected="instance"))

    def test_d06_fault_bind_is_placement_not_timing(self):
        items = sva.inspect_bytes(b"module m(input clk);endmodule\nbind m chk u(.clk(clk));\n")["items"]
        bind = [x for x in items if x["kind"] == "bind"][0]
        self.assertIsNone(timing.interpret(bind)["relation"])


class V59AT(unittest.TestCase):
    def test_at01_contract_oracle_matches_spec_values(self):
        text = (ROOT / "tests/contracts/verification-evidence-oracles.json").read_text(encoding="utf-8")
        i = text.index('"SVA-D01"')
        self.assertIn('"overlappedConsequentEdge": 5', text[i:i + 300])
        self.assertIn('"nonoverlappedConsequentEdge": 6', text[i:i + 300])

    def _oracle_d01(self):
        data = json.loads((ROOT / "tests/contracts/verification-evidence-oracles.json").read_text(encoding="utf-8"))
        cases = [c for v in data.values() if isinstance(v, list) for c in v
                 if isinstance(c, dict) and c.get("id") == "SVA-D01"]
        self.assertEqual(len(cases), 1)
        return cases[0]

    def _impl_edges(self, same_row, next_row, base):
        return (edge(base, timing.interpret(same_row)["relation"]),
                edge(base, timing.interpret(next_row)["relation"]))

    def test_at01_implementation_matches_independent_oracle(self):
        o = self._oracle_d01()
        r = rows()
        self.assertTrue(o["input"]["antecedentSingleCycle"])
        self.assertEqual(self._impl_edges(r["a_same"], r["p_ack"], o["input"]["antecedentEdge"]),
                         (o["expected"]["overlappedConsequentEdge"], o["expected"]["nonoverlappedConsequentEdge"]))

    def test_at01_fault_oracle_mismatch_detected(self):
        o = self._oracle_d01()
        r = rows()
        swapped = json.loads(json.dumps(r["a_same"]))
        swapped["components"]["implication"] = "|=>"
        got = self._impl_edges(swapped, r["p_ack"], o["input"]["antecedentEdge"])
        self.assertNotEqual(got, (o["expected"]["overlappedConsequentEdge"],
                                  o["expected"]["nonoverlappedConsequentEdge"]))

    def test_at02_missing_mismatch_unknown_distinct(self):
        missing = state(None)["state"]
        unknown = state(dict(attemptCount=None))["state"]
        mismatch = js(dict(init=dict(snapshotId="S", profileId="p"),
                           steps=[["selectAttempt", dict(snapshotId="T", profileId="p")]]))[0]["results"][0]
        self.assertEqual((missing, unknown, mismatch), ("unavailable", "unknown", dict(rejected="snapshot")))

    def test_at03_source_to_code_and_evidence_to_source(self):
        r = rows()["a_same"]
        out = js(dict(init=dict(snapshotId="S", profileId="p"),
                      steps=[["selectComponent", r, "antecedent"],
                             ["selectInstance", dict(instanceRef="i", profileId="p")],
                             ["selectAttempt", dict(snapshotId="S", profileId="p", assertionInstanceRef="i",
                                                    attemptRef="a1", time=40)]]))[0]
        self.assertEqual(out["results"][0]["spans"], [r["components"]["antecedent"]["span"]])
        self.assertEqual((out["state"]["attemptRef"], out["state"]["sourceTime"]), ("a1", 40))

    def test_at03_reverse_source_to_evidence_lookup(self):
        def sp(a, b):
            return dict(startLine=a, startColumn=1, endLine=b, endColumn=10)
        ev = lambda ref, span, **k: {**dict(attemptRef=ref, snapshotId="S", profileId="p", sourceSpan=span), **k}
        evs = [ev("hit", sp(5, 5)), ev("far", sp(20, 20)), ev("demo", sp(5, 5), demo=True),
               ev("otherprof", sp(5, 5), profileId="q"), ev("nospan", None), ev("bad", sp(9, 3))]
        got = sva.evidence_for_span(sp(4, 6), evs, "S", "p")
        self.assertEqual([e["attemptRef"] for e in got], ["hit"])
        self.assertEqual(sva.evidence_for_span(sp(4, 6), evs, "S2", "p"), [])
        self.assertEqual(sva.evidence_for_span(dict(startLine=1), evs, "S", "p"), [])

    def test_at04_foreign_snapshot_profile_not_mixed(self):
        base = dict(snapshotId="S", profileId="p", assertionInstanceRef="i", attemptRef="a", time=1)
        out = js(dict(init=dict(snapshotId="S", profileId="p"),
                      steps=[["selectAttempt", dict(base, snapshotId="S2")],
                             ["selectAttempt", dict(base, profileId="p2")],
                             ["selectInstance", dict(instanceRef="i", profileId="p2")]]))[0]
        self.assertEqual(out["results"], [dict(rejected="snapshot"), dict(rejected="profile"),
                                          dict(rejected="profile")])
        self.assertIsNone(out["state"]["attemptRef"])

    def test_at05_not_run_contract_entries_are_not_results(self):
        data = json.loads((ROOT / "tests/contracts/verification-domain-detail-cases.json").read_text(encoding="utf-8"))
        items = [c for v in data.values() if isinstance(v, list) for c in v
                 if isinstance(c, dict) and str(c.get("id", "")).startswith("SVA-D")]
        self.assertEqual(len(items), 6)
        self.assertTrue(all(c["status"] == "not_run" for c in items))
        self.assertEqual(state(None)["state"], "unavailable")

    def test_at05_demo_evidence_excluded(self):
        s = state(dict(demo=True, attemptCount=3, nonvacuousPassCount=3, vacuousCount=0))
        self.assertEqual(s["state"], "excluded-demo")
        real = state(dict(demo=False, attemptCount=3, nonvacuousPassCount=3, vacuousCount=0))
        self.assertEqual(real["state"], "nonvacuous-pass")


if __name__ == "__main__":
    unittest.main()
