// Fixed-anchor synthetic reference; not production stimulus matching.
import {readFileSync} from "node:fs";
const vectors=JSON.parse(readFileSync(new URL("./stimulus-conformance-vectors.json",import.meta.url),"utf8"));
function evaluate(c){
 if(!c.current)return {status:"stale",diagnostics:[]};
 if(!c.plan.length)return {status:"error",diagnostics:[]};
 const key=x=>JSON.stringify([x.domain,x.instance,x.edge,x.phase,x.signal]);
 const index=new Map();
 for(const o of c.observations){const k=key(o);if(!index.has(k))index.set(k,new Set());index.get(k).add(o.value);}
 const diagnostics=[];
 for(const p of c.plan){const values=index.get(key(p)); let status;
 if(!values||values.size===0) status=c.windowClosed?"unknown":"pending";
 else if(values.size>1)status="conflict";
 else {const v=[...values][0];status=!Number.isInteger(v)?"unknown":v===p.value?"matched":p.phase==="pre_sample"?"precondition_not_met":"mismatch";}
 diagnostics.push({edge:p.edge,signal:p.signal,phase:p.phase,status});}
 const order=["conflict","precondition_not_met","mismatch","unknown","pending"];
 return {status:order.find(s=>diagnostics.some(d=>d.status===s))??"matched",diagnostics};
}
let count=0;
for(const c of vectors.cases){const r=evaluate(c);if(r.status!==c.expected)throw Error(c.id+": "+JSON.stringify(r));count++;}
console.log(`PASS ${count} synthetic stimulus controls`);
