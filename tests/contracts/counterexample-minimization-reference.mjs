// Synthetic counterexample reduction reference, not actual RTL replay.
import {readFileSync} from "node:fs";
const vectors=JSON.parse(readFileSync(new URL("./counterexample-minimization-vectors.json",import.meta.url),"utf8"));
function replay(c,s){
 if(c.kind==="table")return Object.hasOwn(c.outcomes,s)?c.outcomes[s]:"not_reproduced";
 let occ=c.seed;
 for(const token of s){
  if(!"W R I B".split(" ").includes(token))return "invalid";
  const wr=token==="W"||token==="B",rd=token==="R"||token==="B";
  const expectedWA=wr&&occ<8, mutantWA=wr&&(occ<8||rd), ra=rd&&occ>0;
  if(expectedWA!==mutantWA)return "reproduced";
  occ+=Number(mutantWA)-Number(ra);
 }
 return "not_reproduced";
}
function reduce(c){
 const baseline=replay(c,c.input);
 if(baseline!=="reproduced")return {minimum:baseline,best:null,attempts:0};
 let best=c.input,attempts=0;
 const cache=new Map([[best,baseline]]);
 const query=s=>{
  if(cache.has(s))return cache.get(s);
  if(attempts>=c.budget)return "budget";
  attempts++;const r=replay(c,s);cache.set(s,r);return r;
 };
 const resolved=r=>["not_reproduced","different_failure","invalid"].includes(r);
 let clean=false;
 for(;;){
  clean=true;let improved=false;
  for(let i=0;i<best.length;i++){
   const s=best.slice(0,i)+best.slice(i+1);const r=query(s);
   if(r==="reproduced"){best=s;improved=true;break;}
   if(!resolved(r))clean=false;
  }
  if(!improved)break;
 }
 let minimum=clean?"local_minimal":"best_found";
 // Exhaustive subsequences only; empty included. A separate modeled universe.
 if(c.global!==false&&c.input.length<=16){
  const universe=new Set([""]);
  for(const ch of c.input)for(const s of [...universe])universe.add(s+ch);
  const ordered=[...universe].sort((a,b)=>a.length-b.length||a.localeCompare(b));
  let complete=true;
  for(const s of ordered){
   if(s.length>=best.length)break;
   const r=query(s);
   if(r==="reproduced"){best=s;break;}
   if(!resolved(r))complete=false;
  }
  minimum=complete?"global_minimum_scoped":(minimum==="local_minimal"&&best===c.input?"local_minimal":"best_found");
 }
 return {minimum,best,attempts,finalReplay:replay(c,best)};
}
let count=0;
for(const c of vectors.cases){const r=reduce(c);if(r.minimum!==c.minimum||r.best!==c.expected)throw Error(c.id+": "+JSON.stringify(r));count++;}
console.log(`PASS ${count} synthetic counterexample controls`);
