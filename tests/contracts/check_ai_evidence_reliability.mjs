// Limited synthetic reference, not real parsing, semantic proof, independence or execution evidence.
import {readFileSync} from "node:fs";
function relation(c) {
  if(c.contextKnown!==true)return "unknown";
  const rows=c.rows.filter(r=>r.legal===true);
  if(rows.some(r=>typeof r.p!=="boolean")||c.rows.some(r=>typeof r.legal!=="boolean"))return "unknown";
  const yes=rows.some(r=>r.p===true),no=rows.some(r=>r.p===false);
  if(!rows.length)return c.complete===true?"empty_or_inconsistent":"unknown";
  if(c.quantifier==="universal"){
    if(no)return c.witnessValidated!==true?"counterexample_candidate":yes?"mixed_relation":"refuted_scoped";
    return c.complete===true&&c.modelValidated===true?"entailed_scoped":"unknown";
  }
  if(c.quantifier==="existential"){
    if(yes)return c.witnessValidated===true?"scoped_exists":"unknown";
    return c.complete===true&&c.modelValidated===true?"scoped_absent":"unknown";
  }
  return "unknown";
}
function claim(c) {
  const evidence=c.evidence;
  if(c.authorized!==true)return "forbidden";
  if(!evidence.every(e=>e.scope===c.scope))return "stale";
  if(!evidence.every(e=>e.valid===true))return "invalid_reference";
  if(c.context!=="complete")return c.claimKind==="specification_gap"?"incomplete_search":"needs_input";
  if(c.cyclic===true)return "unsupported";
  if(!c.typePhaseKnown||!c.childrenComplete)return "unknown";
  if(c.contradictoryEvidence===true)return "conflict";
  const kinds=new Set(evidence.filter(e=>e.approved===true).map(e=>e.kind));
  const required={
    normative_expectation:["spec"],
    rtl_behavior:["rtl"],
    execution_result:["run","stimulus","checker","trace"],
    verification_gap:["spec","obligation","coverage_analysis"],
    specification_gap:["retrieval_audit"],
    equivalence:["model","proof"],
    reachability:["model","witness"],
    recommendation:["proposal_basis"]
  }[c.claimKind];
  if(!required||!required.every(k=>kinds.has(k)))return "unsupported";
  if(c.claimKind==="execution_result"&&!(c.runCompleted&&c.observationKnown&&c.checkerActive))return "unknown";
  if(c.claimKind==="specification_gap")return c.searchComplete&&c.derivationReviewed?"gap_candidate":"incomplete_search";
  if(c.claimKind==="recommendation")return "recommendation_candidate";
  if(c.semantic==="counterexample_candidate")return "counterexample_candidate";
  if(["refuted_scoped","mixed_relation"].includes(c.semantic))return "refuted_scoped";
  if(c.semantic!=="entailed_scoped"&&c.semantic!=="scoped_exists"&&c.semantic!=="observed_scoped")return "unknown";
  if(c.universalBeyondEvidence===true)return "unknown";
  if(c.claimKind==="verification_gap")return "gap_candidate";
  return "supported_scoped";
}
function review(c) {
  if(c.authorized!==true||c.assessmentDigest!==c.reviewDigest)return "ineligible";
  if(c.claimStatus!=="supported_scoped"||c.requiredChecksPass!==true||c.unresolved!==0)return "ineligible";
  return c.humanApproved===true?"review_eligible":"needs_review";
}
function metrics(c) {
  const n=c.correct+c.incorrect+c.abstained+c.unprocessed, decided=c.correct+c.incorrect;
  if(c.total!==null&&c.total!==n)return {status:"invalid_inventory"};
  const div=(a,b)=>b===0?null:a/b;
  return {status:"ok",selectiveAccuracy:div(c.correct,decided),decisionCoverage:c.total===null?null:div(decided,n),correctPerTarget:c.total===null?null:div(c.correct,n),incorrectPerTarget:c.total===null?null:div(c.incorrect,n)};
}
const functions={relation,claim,review,metrics};
const cases=JSON.parse(readFileSync(new URL("./ai-evidence-reliability-vectors.json",import.meta.url),"utf8")).cases;
let failures=0;
for(const c of cases){const actual=functions[c.kind](c);if(JSON.stringify(actual)!==JSON.stringify(c.expected)){failures++;console.error(c.id,actual,c.expected);}}
console.log(`${cases.length-failures}/${cases.length} synthetic vectors passed`);if(failures)process.exitCode=1;
