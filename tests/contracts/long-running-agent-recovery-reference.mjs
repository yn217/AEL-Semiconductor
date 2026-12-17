// Single-process in-memory reference, not real durable worker orchestration.
import {readFileSync} from "node:fs";
const vectors=JSON.parse(readFileSync(new URL("./long-running-agent-recovery-vectors.json",import.meta.url),"utf8"));
function simulate(c){
 let generation=0,scope=0,budget=c.budget??Infinity,mode="running",last="init";
 const states=Array.from({length:c.n},()=>"queued"),owners=new Map(),attempts=new Map();
 function recover(){for(let k=0;k<states.length;k++)if(states[k]==="running"){states[k]="queued";owners.delete(k);}}
 for(const [op,...args] of c.ops){
  if(op==="claim"){
   const [id,keys,time,ttl]=args;
   if(mode!=="running"){last=mode;continue;}
   if(attempts.has(id)||!keys.length||new Set(keys).size!==keys.length||keys.some(k=>states[k]!=="queued"||(c.deps?.[k]??[]).some(d=>states[d]!=="done"))){last="not_ready";continue;}
   if(budget<1){last="budget";continue;}budget--;
   attempts.set(id,{keys,generation,scope,expiry:time+ttl,committed:null});
   for(const k of keys){states[k]="running";owners.set(k,id);}last="claimed";
  }else if(op==="commit"){
   const [id,keys,time,valid=true]=args,a=attempts.get(id),unique=[...new Set(keys)].sort((x,y)=>x-y),digest=JSON.stringify(unique);
   if(!a||a.scope!==scope||mode==="canceled"){last="rejected";continue;}
   if(a.committed!==null){last=a.committed===digest?"idempotent":"conflict";continue;}
   if(a.generation!==generation||time>=a.expiry||a.keys.some(k=>states[k]!=="running"||owners.get(k)!==id)){last="rejected";continue;}
   if(!valid){last="invalid_result";continue;}
   if(unique.some(k=>!a.keys.includes(k))){last="invalid_keys";continue;}
   a.committed=digest;
   for(const k of a.keys){states[k]=unique.includes(k)?"done":"queued";owners.delete(k);}last="accepted";
  }else if(op==="expire"){for(const [k,id] of owners)if(attempts.get(id).expiry<=args[0]){states[k]="queued";owners.delete(k);}last="expired";}
  else if(op==="restart"){generation++;recover();last="recovered";}
  else if(op==="version"){scope++;generation++;recover();for(let k=0;k<states.length;k++)states[k]="queued";last="stale";}
  else if(op==="block"){if(states[args[0]]==="queued")states[args[0]]="blocked";last="blocked";}
  else if(op==="pause"){mode="paused";last="paused";}
  else if(op==="resume"){if(mode!=="canceled")mode="running";last=mode;}
  else if(op==="cancel"){mode="canceled";generation++;recover();last="canceled";}
 }
 const done=states.filter(s=>s==="done").length;return {done,remaining:c.n-done,last};
}
let count=0;
for(const c of vectors.cases){const r=simulate(c);if(JSON.stringify(r)!==JSON.stringify(c.expected))throw Error(c.id+": "+JSON.stringify(r));count++;}
console.log(`PASS ${count} synthetic recovery controls`);
