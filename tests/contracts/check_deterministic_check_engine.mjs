// Synthetic reference only: no real AST, EDA, validation of provenance, or concurrency.
import {readFileSync} from 'node:fs';
function graph(c){
  const nodes=new Set(c.nodes);
  if(!nodes.has(c.source)||!nodes.has(c.target)||c.edges.some(e=>!nodes.has(e.from)||!nodes.has(e.to)))return {verdict:"unknown",path:[]};
  const edges=c.edges.filter(e=>c.kinds.includes(e.kind)&&!(c.stopAtSequential&&e.sequential));
  const order=(a,b)=>a.id<b.id?-1:a.id>b.id?1:0;
  const eligible=edges.slice().sort(order);
  function search(allowPossible){
    const visited=new Set([c.source]),q=[{node:c.source,path:[]}];
    for(let i=0;i<q.length;i++){
      const cur=q[i];
      for(const e of eligible){
        if(e.from!==cur.node||(!allowPossible&&e.certainty!=="certain"))continue;
        const path=[...cur.path,e.id];
        if(e.to===c.target)return path;
        if(!c.direct&&!visited.has(e.to)){visited.add(e.to);q.push({node:e.to,path});}
      }
    }
    return null;
  }
  const certain=search(false);
  if(certain)return {verdict:"fail",path:certain};
  const possible=search(true);
  if(possible)return {verdict:"unknown",path:possible};
  return {verdict:c.complete?"pass":"unknown",path:[]};
}
function table(c){
  const diagnostics=[],rows=[...c.rows].sort((a,b)=>a.id<b.id?-1:a.id>b.id?1:0);
  let knownDomain=0,unknown=false,violation=false;
  const add=(row,code,blocking)=>{diagnostics.push([row,code]);if(blocking)violation=true;};
  for(const row of rows){
    if(row.legal===false)continue;
    if(row.legal!==true){unknown=true;add(row.id,"unknown_domain",false);continue;}
    knownDomain++;
    const active=row.rules.filter(r=>r.applies===true),uncertain=row.rules.some(r=>r.applies!==true&&r.applies!==false);
    if(uncertain){unknown=true;add(row.id,"unknown_condition",false);}
    if(active.length===0&&!uncertain)add(row.id,"gap",true);
    if(active.length>1)add(row.id,"overlap",c.exclusive===true);
    const known=active.filter(r=>r.expected!==null&&r.expected!==undefined);
    if(known.length!==active.length){unknown=true;add(row.id,"unknown_expected",false);}
    if(new Set(known.map(r=>r.expected)).size>1)add(row.id,"conflict",true);
  }
  if(knownDomain===0&&!unknown&&c.complete===true)return {verdict:"unknown",complete:false,diagnostics:[["$domain","empty_domain"]]};
  const complete=c.complete===true&&!unknown;
  return {verdict:violation?"fail":complete?"pass":"unknown",complete,diagnostics};
}
function aggregate(c){
  const required=new Set(c.required),optional=new Set(c.optional);
  if(required.size!==c.required.length||optional.size!==c.optional.length||c.optional.some(k=>required.has(k)))return {state:"invalid_plan",complete:false,missing:[],optionalFailures:[]};
  const seen=new Map();
  for(const r of c.results){
    if(seen.has(r.key)||(!required.has(r.key)&&!optional.has(r.key))||r.plan!==c.plan||r.trusted!==true||r.inputMatches!==true)return {state:"invalid_result",complete:false,missing:[],optionalFailures:[]};
    seen.set(r.key,r);
  }
  const missing=c.required.filter(k=>!seen.has(k)).sort();
  const result=c.required.map(k=>seen.get(k)).filter(Boolean);
  const optionalFailures=c.optional.filter(k=>seen.get(k)?.verdict==="fail").sort();
  const evaluatedPass=result.filter(r=>r.verdict==="pass"&&r.scopeComplete===true).length;
  const approvedNa=result.filter(r=>r.verdict==="not_applicable"&&r.naApproved===true).length;
  const failure=result.some(r=>r.verdict==="fail");
  const complete=c.enumerationComplete===true&&missing.length===0&&result.every(r=>r.verdict==="pass"&&r.scopeComplete===true||r.verdict==="not_applicable"&&r.naApproved===true||r.verdict==="fail"&&r.scopeComplete===true);
  let state;
  if(failure)state="fail";
  else if(!complete)state="incomplete";
  else if(required.size===0)state=c.emptyApproved===true?"no_targets_reviewed":"incomplete";
  else if(evaluatedPass>0&&evaluatedPass+approvedNa===required.size)state="scoped_pass";
  else if(approvedNa===required.size)state="not_applicable";
  else state="incomplete";
  return {state,complete:complete&&state!=="incomplete",missing,optionalFailures};
}
function dependency(c) {
  const keys=new Set(c.keys);
  if(keys.size!==c.keys.length||c.edges.some(e=>!keys.has(e.from)||!keys.has(e.to)))return {state:"invalid_plan",ready:[],blocked:[]};
  const adj=new Map(c.keys.map(k=>[k,[]])),degree=new Map(c.keys.map(k=>[k,0]));
  for(const e of c.edges){adj.get(e.from).push(e.to);degree.set(e.to,degree.get(e.to)+1);}
  let q=c.keys.filter(k=>degree.get(k)===0).sort(),visited=0;
  while(q.length){const k=q.shift();visited++;for(const to of adj.get(k)){degree.set(to,degree.get(to)-1);if(degree.get(to)===0){q.push(to);q.sort();}}}
  if(visited!==c.keys.length)return {state:"invalid_plan",ready:[],blocked:[]};
  const ready=[],blocked=[];
  for(const key of [...c.keys].sort()){
    if(c.results[key])continue;
    const needs=c.edges.filter(e=>e.to===key);
    const ok=needs.every(e=>{
      const r=c.results[e.from];
      if(!r||r.current!==true||r.finished!==true)return false;
      if(e.kind==="requires_artifact")return r.artifactComplete===true;
      if(e.kind==="requires_pass")return r.verdict==="pass"&&r.scopeComplete===true;
      return e.kind==="ordering_only";
    });
    (ok?ready:blocked).push(key);
  }
  return {state:"valid_plan",ready,blocked};
}
const functions={graph,table,aggregate,dependency};
const cases=JSON.parse(readFileSync(new URL("./deterministic-check-engine-vectors.json",import.meta.url),"utf8")).cases;
let failures=0;
for(const c of cases){const actual=functions[c.kind](c);if(JSON.stringify(actual)!==JSON.stringify(c.expected)){failures++;console.error(c.id,actual,c.expected);}}
console.log(`${cases.length-failures}/${cases.length} synthetic vectors passed`);if(failures)process.exitCode=1;
