// Synthetic reference only. Dependencies, cache/publish flags and toy DAG input are normalized beforehand.
import {readFileSync} from 'node:fs';
function invalidation(c){
  const old=new Set(c.oldKeys),next=new Set(c.newKeys);
  const retired=[...old].filter(k=>!next.has(k)).sort();
  const fallback=()=>({state:"full_reanalysis",affected:[...next].sort(),retired});
  if(!c.complete||!c.capability||c.oldKeys.length!==old.size||c.newKeys.length!==next.size)return fallback();
  const union=new Set([...old,...next]);
  if(c.changes.some(k=>!union.has(k))||c.oldEdges.some(([p,d])=>!old.has(p)||!old.has(d))||c.newEdges.some(([p,d])=>!next.has(p)||!next.has(d)))return fallback();
  const oldBy=new Map(),newBy=new Map();
  for(const [p,d] of c.oldEdges){if(!oldBy.has(d))oldBy.set(d,new Set());oldBy.get(d).add(p);}
  for(const [p,d] of c.newEdges){if(!newBy.has(d))newBy.set(d,new Set());newBy.get(d).add(p);}
  const roots=new Set([...c.changes,...retired,...[...next].filter(k=>!old.has(k))]);
  for(const k of next){
    if(!old.has(k))continue;
    const a=[...(oldBy.get(k)??[])].sort(),b=[...(newBy.get(k)??[])].sort();
    if(JSON.stringify(a)!==JSON.stringify(b))roots.add(k);
  }
  const rev=new Map();
  for(const [p,d] of [...c.oldEdges,...c.newEdges]){if(!rev.has(p))rev.set(p,new Set());rev.get(p).add(d);}
  const queue=[...roots],visited=new Set(roots);
  for(let i=0;i<queue.length;i++)for(const d of rev.get(queue[i])??[]){if(!visited.has(d)){visited.add(d);queue.push(d);}}
  return {state:"closure_complete",affected:[...visited].filter(k=>next.has(k)).sort(),retired};
}
function reuse(c){
  if(c.authorized!==true)return "forbidden";
  if(c.capability!==true||c.closureComplete!==true||c.artifactVerified!==true||c.quality!=="complete")return "recompute";
  if(c.stage!==c.cachedStage||c.scope!==c.cachedScope||c.engine!==c.cachedEngine||c.input!==c.cachedInput)return "recompute";
  if(c.raw!==c.cachedRaw){
    if(c.stage==="L0"||c.semanticVerified!==true||c.currentMapVerified!==true)return "recompute";
    return "reuse_semantic_rebind";
  }
  if(c.currentMapVerified!==true)return "recompute";
  return "reuse_candidate_rebind";
}
function publish(c){
  if(c.authorized!==true)return "forbidden";
  if(c.lease!==c.liveLease||c.target!==c.actualManifest||c.base!==c.liveBase)return "stale";
  if(c.canceled||c.failed||!c.artifactsVerified)return "reject";
  if(c.closureComplete&&c.requiredStagesComplete)return "publish_complete";
  if(c.partialAllowed&&c.partialScopesExplicit)return "publish_partial";
  return "hold";
}
function incremental(c){
  // Toy dependency DAG. Ordered dependency list semantics: value + sum((index+1)*dependencyValue).
  const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
  const keys=o=>Object.keys(o).sort();
  function full(nodes){
    const memo=new Map(),visiting=new Set();
    function evalNode(id){
      if(!own(nodes,id)||visiting.has(id))throw Error("invalid DAG");
      if(memo.has(id))return memo.get(id);
      visiting.add(id);
      const n=nodes[id],v=n.value+n.deps.reduce((s,d,i)=>s+(i+1)*evalNode(d),0);
      visiting.delete(id);memo.set(id,v);return v;
    }
    for(const k of keys(nodes))evalNode(k);
    return Object.fromEntries([...memo.entries()].sort(([a],[b])=>a<b?-1:a>b?1:0));
  }
  const oldKeys=keys(c.old),newKeys=keys(c.next);
  const edges=o=>keys(o).flatMap(k=>o[k].deps.map(p=>[p,k]));
  const changes=newKeys.filter(k=>own(c.old,k)&&(c.old[k].value!==c.next[k].value||JSON.stringify(c.old[k].deps)!==JSON.stringify(c.next[k].deps)));
  try{
    const oldValues=full(c.old),newValues=full(c.next);
    const plan=invalidation({oldKeys,newKeys,oldEdges:edges(c.old),newEdges:edges(c.next),changes,complete:c.complete,capability:c.capability});
    const dirty=new Set(plan.affected),values=new Map(),reused=[];
    for(const k of newKeys)if(!dirty.has(k)&&own(oldValues,k)){values.set(k,oldValues[k]);reused.push(k);}
    let pending=newKeys.filter(k=>!values.has(k));
    while(pending.length){
      const before=pending.length;pending=pending.filter(k=>{
        const n=c.next[k];if(!n.deps.every(d=>values.has(d)))return true;
        values.set(k,n.value+n.deps.reduce((s,d,i)=>s+(i+1)*values.get(d),0));return false;
      });
      if(pending.length===before)throw Error("invalid DAG");
    }
    const actual=Object.fromEntries([...values.entries()].sort(([a],[b])=>a<b?-1:a>b?1:0));
    return {state:plan.state,affected:plan.affected,retired:plan.retired,reused,equal:JSON.stringify(actual)===JSON.stringify(newValues),values:actual};
  }catch(e){return {state:"invalid_dag"};}
}
const functions={invalidation,reuse,publish,incremental};
const cases=JSON.parse(readFileSync(new URL("./incremental-rtl-analysis-vectors.json",import.meta.url),"utf8")).cases;
let failures=0;
for(const c of cases){const actual=functions[c.kind](c);if(JSON.stringify(actual)!==JSON.stringify(c.expected)){failures++;console.error(c.id,actual,c.expected);}}
console.log(`${cases.length-failures}/${cases.length} synthetic vectors passed`);if(failures)process.exitCode=1;
