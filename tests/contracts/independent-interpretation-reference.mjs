// Synthetic blind-lane comparison reference; not an AI orchestration or security implementation.
import {readFileSync} from "node:fs";
const vectors=JSON.parse(readFileSync(new URL("./independent-interpretation-vectors.json",import.meta.url),"utf8"));
function reconcile(c){
 const {a,b}=c;
 const admissible=x=>x&&x.valid&&x.scope==="S";
 const good=[a,b].filter(admissible);
 const union=[...new Set(good.flatMap(x=>x.findings))].sort();
 const stop=status=>({status,union,commonMissing:null});
 if([a,b].some(x=>x&&x.scope!=="S"))return stop("stale");
 if(!a||!b||!a.valid||!b.valid||!a.complete||!b.complete)return stop("incomplete");
 if(!a.blind||!b.blind)return stop("independence_unverified");
 if(a.source!==b.source)return stop("context_difference");
 const commonMissing=c.required.filter(k=>!a.covered.includes(k)&&!b.covered.includes(k));
 const out=status=>({status,union,commonMissing});
 if(a.assumptions!==b.assumptions)return out("assumption_difference");
 if(a.applicable!==b.applicable)return out("applicability_difference");
 if(!a.applicable)return out("not_applicable_candidate");
 if(a.observable!==b.observable)return out("observable_difference");
 if(a.phase!==b.phase)return out("time_difference");
 const ak=Object.keys(a.rows).sort(),bk=Object.keys(b.rows).sort();
 if(!ak.length&&!bk.length)return out("unknown");
 if([...Object.values(a.rows),...Object.values(b.rows)].some(v=>!Array.isArray(v)||!v.length))return out("unknown");
 const shared=ak.filter(k=>Object.hasOwn(b.rows,k));let unequal=false;
 for(const k of shared){
  const l=new Set(a.rows[k]),r=new Set(b.rows[k]);
  if(![...l].some(x=>r.has(x)))return out("expectation_conflict");
  if(l.size!==r.size||[...l].some(x=>!r.has(x)))unequal=true;
 }
 if(JSON.stringify(ak)!==JSON.stringify(bk))return out("condition_difference");
 if(unequal)return out("expectation_difference");
 const af=new Set(a.findings),bf=new Set(b.findings);
 if(af.size!==bf.size||[...af].some(x=>!bf.has(x)))return out(!af.size||!bf.size?"one_sided_finding":"finding_difference");
 return out("agreement_candidate");
}
let count=0;
for(const c of vectors.cases){const r=reconcile(c);if(JSON.stringify(r)!==JSON.stringify(c.expected))throw Error(c.id+": "+JSON.stringify(r));count++;}
console.log(`PASS ${count} synthetic interpretation controls`);
