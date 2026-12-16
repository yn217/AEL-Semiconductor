// Limited synthetic checks over pre-normalized complete sets; no actual lease, Git or DB.
import {readFileSync} from "node:fs";
function classify(c) {
  if(c.authorized===false) return ["forbidden"];
  if(c.sameBase===false) return ["stale"];
  if(c.known===false) return ["unknown"];
  const [a,b]=[c.a,c.b];
  const has=(x,y)=>x.some(k=>y.includes(k));
  const result=[];
  if(has(a.w,b.w))result.push("write_write");
  if(has(a.w,b.r)||has(b.w,a.r))result.push("read_write");
  if(has(a.i,[...b.w,...b.r,...b.i])||has(b.i,[...a.w,...a.r,...a.i]))result.push("semantic_overlap");
  return result.length?result:["disjoint_candidate"];
}
function gate(c) {
  if(!c.auth)return "forbidden";
  if(!(c.epoch===c.liveEpoch&&c.now<c.expiry))return "stale_lease";
  if(c.base!==c.head)return "stale_base";
  if(!c.closureKnown||c.conflicts!==0)return "blocked";
  if(c.tree!==c.checkTree||c.tree!==c.reviewTree)return "stale_evidence";
  if(!c.allRequiredPass||!c.reviewApproved)return "incomplete";
  return "eligible";
}
const vectors=JSON.parse(readFileSync(new URL("./parallel-agent-conflict-vectors.json",import.meta.url),"utf8")).cases;
let failures=0;
for(const c of vectors){const actual=c.kind==="pair"?classify(c):gate(c);if(JSON.stringify(actual)!==JSON.stringify(c.expected)){failures++;console.error(c.id,actual,c.expected);}}
console.log(`${vectors.length-failures}/${vectors.length} synthetic vectors passed`);if(failures)process.exitCode=1;
