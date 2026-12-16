// Synthetic decisions only; not production defect workflow.
import {readFileSync} from "node:fs";
const vectors=JSON.parse(readFileSync(new URL("./defect-knowledge-regression-vectors.json",import.meta.url),"utf8"));
function evaluate(c){
 const x=c.input;
 if(c.mode==="closure"){
  if(x.newOccurrence)return "reopen_candidate";
  if(!x.scopeCurrent)return "stale";
  if(!["approved","exception_approved"].includes(x.cause)||!x.originalReproduced||!x.fixTargetChecked||x.stimulus!=="matched"||x.checker!=="approved"||!x.requiredCheckpoints.length||!x.requiredCheckpoints.every(v=>v==="pass")||!x.actions.length||!x.actions.every(v=>v==="done")||x.impactRegression!=="pass"||x.escapeAction!=="done"||x.review!=="approved")return "blocked";
  return x.cause==="exception_approved"?"exception_review":"eligible";
 }
 if(!x.access)return "access_denied";
 if(!x.current)return "stale";
 if(!x.approvedLesson||!x.facts.length)return "unknown";
 if(x.facts.includes("conflict"))return "conflict";
 if(x.facts.some(v=>v!=="true"&&v!=="false"))return "unknown";
 return x.facts.includes("false")?"not_applicable_candidate":"applicable_candidate";
}
let count=0;
for(const c of vectors.cases){const result=evaluate(c);if(result!==c.expected)throw Error(c.id+": "+result);count++;}
console.log(`PASS ${count} synthetic defect decisions`);
