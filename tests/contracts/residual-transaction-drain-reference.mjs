// Synthetic residual classification reference; not a DUT ledger implementation.
import {readFileSync} from "node:fs";
const vectors=JSON.parse(readFileSync(new URL("./residual-transaction-drain-vectors.json",import.meta.url),"utf8"));
function evaluate(c){
 const x=c.input;
 if(c.mode==="credit"){
  if(!x.known||!Number.isInteger(x.observedPost))return "unknown";
  if(!Number.isInteger(x.capacity)||x.capacity<1||!Number.isInteger(x.pre)||x.pre<0||x.pre>x.capacity||![0,1].includes(x.sent)||![0,1].includes(x.returned))return "invalid";
  if(x.pre===0&&x.sent)return "forbidden_send";
  if(x.pre===x.capacity&&!x.sent&&x.returned)return "environment_violation";
  return x.pre-x.sent+x.returned===x.observedPost?"credit_consistent":"credit_mismatch";
 }
 if(!x.current)return "stale";
 if(!x.observed||!x.initialKnown||!x.epochKnown)return "unknown";
 if(x.oldEpochResponse)return "old_epoch_response";
 if(x.aborted&&!x.abortAllowed)return "invalid_abort";
 const terminal=x.terminal||x.aborted;
 const residual=x.holders>0&&!x.retentionAllowed;
 if(terminal&&residual&&x.releaseDue!==null&&x.edge>=x.releaseDue)return "resource_leak";
 if(!terminal&&x.terminalDue!==null&&x.edge>=x.terminalDue)return "missing_terminal";
 if(x.drain){
  if(!x.admissionStopped)return "unknown";
  if(terminal&&!residual)return x.aborted?"aborted":"quiescent_scoped";
  if(x.drainDue!==null&&x.edge>=x.drainDue)return "drain_incomplete";
 }
 if(terminal&&!residual)return x.aborted?"aborted":"pass";
 if(terminal&&residual&&x.releaseDue===null)return "unknown";
 return "pending";
}
let count=0;
for(const c of vectors.cases){const result=evaluate(c);if(result!==c.expected)throw Error(c.id+": "+result);count++;}
console.log(`PASS ${count} synthetic residual controls`);
