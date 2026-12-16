// Synthetic SVA string generator reference only, not production SV generation.
import {readFileSync} from "node:fs";
const vectors=JSON.parse(readFileSync(new URL("./verification-code-generation-vectors.json",import.meta.url),"utf8"));
function generate(p){
 const stop=status=>({status,text:null});
 if(!p.current)return stop("stale");
 if(!p.sourceApproved||!p.bindingApproved)return stop("needs_input");
 if(!p.knownTwoState||p.phase!=="sampled"||p.resetPolicy!=="explicit_guard"||!["assert","cover"].includes(p.kind))return stop("unsupported");
 if(!Number.isInteger(p.offset)||p.offset<0)return stop("invalid");
 if(p.offset>1||(p.kind==="cover"&&p.offset!==0))return stop("unsupported");
 if(!Array.isArray(p.antecedent)||!p.antecedent.length||new Set(p.antecedent).size!==p.antecedent.length)return stop("invalid");
 if(p.kind==="assert"&&(typeof p.consequent!=="string"||typeof p.negate!=="boolean"))return stop("invalid");
 if(p.kind==="cover"&&(p.consequent!==null||p.negate!==false))return stop("invalid");
 const ids=[p.clock,...p.antecedent,...(p.kind==="assert"?[p.consequent]:[])];
 if(ids.some(n=>typeof n!=="string"||!/^[A-Za-z_][A-Za-z0-9_]*$/.test(n)))return stop("invalid");
 // Fixed approved synthetic fixture symbols only. Not an SV identifier resolver.
 const allowed=["rst_n","full","empty","wr_en","rd_en","wr_accept","rd_accept","rd_valid"];
 if(p.clock!=="clk"||ids.slice(1).some(n=>!allowed.includes(n)))return stop("needs_input");
 const ant=`(${p.antecedent.join(" && ")})`;
 const body=p.kind==="cover"?ant:`${ant} ${p.offset===0?"|->":"|=>"} ${p.negate?"!":""}${p.consequent}`;
 return {status:"generated",text:`${p.kind} property (@(posedge ${p.clock}) ${body});`};
}
let count=0;
for(const c of vectors.cases){const r=generate(c.plan);if(r.status!==c.expectedStatus||r.text!==c.expectedText)throw Error(c.id+": "+JSON.stringify(r));count++;}
console.log(`PASS ${count} synthetic generation controls`);
