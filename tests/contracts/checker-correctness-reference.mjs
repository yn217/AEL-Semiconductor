// Reference fixture only, not production checker assessment.
import {readFileSync} from "node:fs";
const data=JSON.parse(readFileSync(new URL("./checker-correctness-vectors.json",import.meta.url),"utf8"));
function run(c){
 const {pre,rst,w,r,observed:o,checker:k}=c;
 if(!c.executionComplete||["wa","ra","occ"].some(x=>!Number.isInteger(o[x])))return {oracle:"unknown",checker:"unobserved",status:"inconclusive"};
 // Reference expectation: independent conditional table.
 const table=pre===0?[[0,0,0],[0,0,0],[1,0,1],[1,0,1]]:pre===8?[[0,0,8],[0,1,7],[0,0,8],[0,1,7]]:[[0,0,pre],[0,1,pre-1],[1,0,pre+1],[1,1,pre]];
 const [wa,ra,occ]=rst?table[w*2+r]:[0,0,0];
 const oracle=o.wa===wa&&o.ra===ra&&o.occ===occ?"conformant":"violating";
 // Candidate checker: formula, with intentional checker defects.
 let a=Number(Boolean(rst&&w&&(pre<8||(k==="allow_full_bypass"&&r))));
 let b=Number(Boolean(rst&&r&&pre>0));
 let q=rst?pre+a-b:0;
 let verdict;
 if(k==="disable_reset"&&!rst)verdict="disabled";
 else if(k==="narrow_trigger"&&!(w&&r))verdict="vacuous";
 else if(k==="suppress_report")verdict="pass";
 else {if(k==="pre_occ")q=pre;verdict=(o.occ===q&&(k==="occ_only"||(o.wa===a&&o.ra===b)))?"pass":"fail";}
 const status=verdict==="fail"?(oracle==="violating"?"correct_reject":"false_positive"):oracle==="violating"?"false_negative":verdict==="pass"?"correct_accept":"inconclusive";
 return {oracle,checker:verdict,status};
}
let count=0;
for(const c of data.cases){const a=run(c);if(a.oracle!==c.oracleVerdict||a.status!==c.expectedStatus)throw Error(c.id+": "+JSON.stringify(a));count++;}
console.log(`PASS ${count} synthetic checker controls`);
