// Synthetic coverage comparison reference; not EDA coverage tool integration.
import {readFileSync} from "node:fs";
const vectors=JSON.parse(readFileSync(new URL("./coverage-delta-analysis-vectors.json",import.meta.url),"utf8"));
function compare(c){
 const old=c.oldMembers, next=c.newMembers;
 for(const side of [old,next]){
  if(new Set(side.map(m=>m.id)).size!==side.length)return {error:"duplicate_id"};
  if(side.some(m=>!["normal","excluded","undecided"].includes(m.eligibility)||!Number.isSafeInteger(m.threshold)||m.threshold<=0||(m.hits!==null&&(!Number.isSafeInteger(m.hits)||m.hits<0))))return {error:"invalid_member"};
 }
 function rate(side,complete){
  if(!complete||side.some(m=>m.eligibility==="undecided"))return null;
  const normal=side.filter(m=>m.eligibility==="normal");
  return normal.length&&normal.every(m=>m.hits!==null)?normal.filter(m=>m.hits>=m.threshold).length/normal.length:null;
 }
 const a=new Map(old.map(m=>[m.id,m])),b=new Map(next.map(m=>[m.id,m]));
 const deltas=[];let count=0,oldHit=0,newHit=0,unknown=0;
 for(const id of [...new Set([...a.keys(),...b.keys()])].sort()){
  const x=a.get(id),y=b.get(id);let status;
  if(!x)status=c.oldComplete?"added":"unknown_presence";
  else if(!y)status=c.newComplete?"removed":"unknown_presence";
  else if(x.semantic!==y.semantic||x.threshold!==y.threshold)status="modified";
  else if(x.eligibility!==y.eligibility)status="eligibility_changed";
  else if(x.eligibility==="excluded")status="not_applicable";
  else if(x.eligibility==="undecided")status="unknown";
  else if(!c.comparable)status="not_comparable";
  else {count++;if(x.hits===null||y.hits===null){unknown++;status="unknown";}else{
   const h=x.hits>=x.threshold,k=y.hits>=y.threshold;
   oldHit+=Number(h);newHit+=Number(k);
   status=h?(k?"retained_hit":"lost_hit"):(k?"gained_hit":"retained_below");
  }}
  deltas.push(id+":"+status);
 }
 const result={deltas,oldRate:rate(old,c.oldComplete),newRate:rate(next,c.newComplete),commonDelta:c.oldComplete&&c.newComplete&&count>0&&!unknown?(newHit-oldHit)/count:null};
 // Fixture only: one required obligation mapped to the same ID, no alternative mappings.
 if(c.required)result.missingObligations=c.newComplete?c.required.filter(id=>!b.has(id)||b.get(id).eligibility==="excluded"):[];
 return result;
}
let count=0;
for(const c of vectors.cases){const r=compare(c);if(JSON.stringify(r)!==JSON.stringify(c.expected))throw Error(c.id+": "+JSON.stringify(r));count++;}
console.log(`PASS ${count} synthetic coverage controls`);
