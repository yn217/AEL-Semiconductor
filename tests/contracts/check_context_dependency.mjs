// Limited synthetic reference only; input graph, payload flags and hashes are pre-normalized.
import {readFileSync} from "node:fs";
function closure(c) {
  const required=new Set(), issues=new Set(), queue=[...c.roots];
  while(queue.length) {
    const id=queue.shift();
    if(required.has(id))continue;
    required.add(id);
    const n=c.nodes[id];
    if(!n){issues.add("missing");continue;}
    if(n.scope!==c.scope){issues.add("stale");continue;}
    if(n.allowed!==true){issues.add("denied");continue;}
    for(const e of n.edges??[]) {
      if(e.kind==="optional")continue;
      if(e.kind==="conditional"){
        if(e.active===false&&e.inactiveEvidence===true)continue;
        if(e.active!==true){issues.add("applicability_unknown");continue;}
      }
      if(e.resolution!=="resolved"||!e.to){issues.add("unresolved");continue;}
      queue.push(e.to);
    }
  }
  if(c.frontier===true)issues.add("frontier");
  return {state:issues.size?"incomplete":"closure_complete",required:[...required].sort(),issues:[...issues].sort()};
}
function gate(c) {
  if(c.requestAuthorized!==true||c.units.some(u=>u.allowed!==true||u.otherLane===true))return "forbidden";
  if(c.manifest!==c.liveManifest||c.outputScope!==c.scope||c.units.some(u=>u.scope!==c.scope))return "stale";
  if(c.closure!=="closure_complete"||c.serializedTokens>c.inputBudget)return "needs_input";
  const supplied=new Map(c.units.map(u=>[u.id,u]));
  if(supplied.size!==c.units.length)return "invalid_reference";
  if(c.required.some(id=>!supplied.has(id))||c.rawRequired.some(id=>supplied.get(id)?.rep!=="raw"))return "needs_input";
  if(c.deliveryVerified!==true)return "context_delivery_unverified";
  if(c.citations.length===0||c.citations.some(r=>!supplied.has(r.id)||supplied.get(r.id).digest!==r.digest||r.exact&&supplied.get(r.id).rep!=="raw"||r.spanValid!==true))return "invalid_reference";
  return "eligible_candidate";
}
function reuse(c){
  if(c.authorized!==true)return "forbidden";
  if(c.manifestInput!==c.liveInput||c.dependencyChanged===true||c.searchScopeChanged===true)return "stale";
  if(c.impactKnown!==true)return "unknown";
  return "reuse_candidate";
}
const cases=JSON.parse(readFileSync(new URL("./context-dependency-vectors.json",import.meta.url),"utf8")).cases;
let failures=0;
for(const c of cases){const actual=c.kind==="closure"?closure(c):c.kind==="gate"?gate(c):reuse(c);if(JSON.stringify(actual)!==JSON.stringify(c.expected)){failures++;console.error(c.id,actual,c.expected);}}
console.log(`${cases.length-failures}/${cases.length} synthetic vectors passed`);if(failures)process.exitCode=1;
