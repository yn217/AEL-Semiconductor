// Synthetic reference only; no real RTL graph extraction, CSR/SCC, guard SAT or persisted cursor.
import {readFileSync} from 'node:fs';
function structure(c){
  const nodes=new Set(c.nodes);
  if(!nodes.has(c.source)||!nodes.has(c.target)||c.edges.some(e=>!nodes.has(e.from)||!nodes.has(e.to)))return {status:"unknown",path:[]};
  const edges=c.edges.map(e=>c.direction==="reverse"?{...e,from:e.to,to:e.from}:e).sort((a,b)=>a.id<b.id?-1:a.id>b.id?1:0);
  if(c.source===c.target&&!c.requireNonempty)return {status:"exact_path",path:[]};
  const adjacency=new Map();for(const e of edges){if(!adjacency.has(e.from))adjacency.set(e.from,[]);adjacency.get(e.from).push(e);}
  let partial=false;
  const q=[{node:c.source,path:[],possible:false,crossings:0}],visited=new Set([JSON.stringify([c.source,false,0])]);
  let possiblePath=null,scanned=0;
  for(let i=0;i<q.length;i++){
    const cur=q[i];if(cur.path.length>=c.depth)continue;
    for(const e of adjacency.get(cur.node)??[]){
      if(scanned===c.edgeBudget){partial=true;break;}scanned++;
      if(!c.kinds.includes(e.kind)||c.stopFF&&e.boundary==="ff"||c.stopCDC&&e.boundary==="cdc"||e.guard===false)continue;
      const cross=cur.crossings+(e.boundary==="ff"?1:0);
      if(cross>c.maxCrossings)continue;
      const possible=cur.possible||e.certainty!=="exact"||e.boundary==="unknown"||e.guard==="unknown";
      const path=[...cur.path,e.id];
      if(e.to===c.target){
        if(!possible)return {status:"exact_path",path};
        if(!possiblePath)possiblePath=path;
      }
      const key=JSON.stringify([e.to,possible,cross]);
      if(!visited.has(key)){visited.add(key);q.push({node:e.to,path,possible,crossings:cross});}
    }
    if(partial)break;
  }
  if(possiblePath)return {status:"possible_path",path:possiblePath};
  return {status:partial?"partial":c.complete?"no_path_scoped":"unknown",path:[]};
}
function bitIntervals(c){
  // Toy exact segment graph, no guards; ranges are half-open.
  const v=new Map();for(const e0 of c.edges){
    const e=c.direction==="reverse"?{...e0,from:e0.to,to:e0.from,s:e0.t,t:e0.s}:e0;
    if(!v.has(e.from))v.set(e.from,[]);v.get(e.from).push(e);
  }
  const q=[{node:c.source,lo:c.lo,hi:c.hi,depth:0}];
  const seen=new Set([JSON.stringify([c.source,c.lo,c.hi,0])]),ranges=[];
  for(let i=0;i<q.length;i++){
    const a=q[i];
    if(a.depth>0&&a.node===c.target)ranges.push([a.lo,a.hi]);
    if(a.depth===c.depth)continue;
    for(const e of v.get(a.node)??[]){
      const l=Math.max(a.lo,e.s),h=Math.min(a.hi,e.s+e.n);
      if(l>=h)continue;
      const [lo,hi]=e.reverse?[e.t+e.s+e.n-h,e.t+e.s+e.n-l]:[e.t+l-e.s,e.t+h-e.s];
      const key=JSON.stringify([e.to,lo,hi,a.depth+1]);
      if(!seen.has(key)){seen.add(key);q.push({node:e.to,lo,hi,depth:a.depth+1});}
    }
  }
  const merged=[];
  for(const r of ranges.sort((a,b)=>a[0]-b[0]||a[1]-b[1])){
    if(merged.length&&r[0]<=merged.at(-1)[1])merged.at(-1)[1]=Math.max(merged.at(-1)[1],r[1]);
    else merged.push([...r]);
  }
  return merged;
}
function bitsOracle(c){
  const adj=c.edges.flatMap(e=>Array.from({length:e.n},(_,i)=>{
    const s=e.s+i,t=e.t+(e.reverse?e.n-1-i:i);return c.direction==="reverse"?[e.to,t,e.from,s]:[e.from,s,e.to,t];
  }));
  let current=new Set(Array.from({length:c.hi-c.lo},(_,i)=>JSON.stringify([c.source,c.lo+i]))),result=new Set();
  for(let i=0;i<c.depth;i++){
    const next=new Set();for(const [from,s,to,t] of adj)if(current.has(JSON.stringify([from,s]))){next.add(JSON.stringify([to,t]));if(to===c.target)result.add(t);}
    current=next;
  }
  const ranges=[];for(const b of [...result].sort((a,b)=>a-b)){
    if(ranges.length&&ranges.at(-1)[1]===b)ranges.at(-1)[1]++;
    else ranges.push([b,b+1]);
  }
  return ranges;
}
function bitCheck(c){const actual=bitIntervals(c),expected=bitsOracle(c);return {ranges:actual,oracleEqual:JSON.stringify(actual)===JSON.stringify(expected)};}
function shortest(c){
  // Unconstrained unweighted directed graphs only. Expand complete layers, stop on proven distance bound.
  const f=new Map(c.nodes.map(n=>[n,[]])),r=new Map(c.nodes.map(n=>[n,[]]));
  for(const [a,b] of c.edges){f.get(a).push(b);r.get(b).push(a);}
  function baseline(){
    const q=[c.source],d=new Map([[c.source,0]]);
    for(let i=0;i<q.length;i++){const v=q[i];if(v===c.target)return d.get(v);for(const w of f.get(v))if(!d.has(w)){d.set(w,d.get(v)+1);q.push(w);}}return null;
  }
  function dual(){
    let a=[c.source],b=[c.target],d1=new Map([[c.source,0]]),d2=new Map([[c.target,0]]),depth1=0,depth2=0,best=c.source===c.target?0:Infinity;
    while(a.length&&b.length&&depth1+depth2<best){
      const forward=a.length<=b.length;
      const front=forward?a:b,own=forward?d1:d2,other=forward?d2:d1,adj=forward?f:r;
      const next=[];
      for(const n of front)for(const w of adj.get(n)){
        if(!own.has(w)){own.set(w,own.get(n)+1);next.push(w);}
        if(other.has(w))best=Math.min(best,own.get(w)+other.get(w));
      }
      if(forward){a=next;depth1++;}else{b=next;depth2++;}
    }
    return Number.isFinite(best)?best:null;
  }
  const a=baseline(),b=dual();return {distance:b,oracleEqual:a===b};
}
function cache(c){
  if(c.authorized!==true)return "forbidden";
  if(c.snapshot!==c.currentSnapshot||c.graph!==c.currentGraph||c.query!==c.currentQuery||c.engine!==c.currentEngine)return "stale";
  if(c.isCursor&&c.token!==c.selectionToken)return "stale";
  if(c.impactKnown!==true||c.frontierChanged)return "recompute";
  if(c.isCursor)return c.frontierSaved?"resume_candidate":"recompute";
  if(c.state==="partial"||c.state==="unknown")return "recompute";
  return "reuse_candidate";
}
const functions={structure,bitCheck,shortest,cache};
const cases=JSON.parse(readFileSync(new URL("./graph-fast-search-vectors.json",import.meta.url),"utf8")).cases;
let failures=0;
for(const c of cases){const actual=functions[c.kind](c);if(JSON.stringify(actual)!==JSON.stringify(c.expected)){failures++;console.error(c.id,actual,c.expected);}}
console.log(`${cases.length-failures}/${cases.length} synthetic vectors passed`);if(failures)process.exitCode=1;
// Deterministic differential sampling supplements the fixed vectors; not exhaustive proof.
let seed=0x147;
function random(n){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return (seed>>>8)%n;}
let differentialFailures=0;
for(let i=0;i<100;i++){
  const nodes=Array.from({length:8},(_,j)=>"n"+j),edges=[];
  for(const a of nodes)for(const b of nodes)if(random(5)===0)edges.push([a,b]);
  const res=shortest({nodes,edges,source:nodes[random(8)],target:nodes[random(8)]});
  if(!res.oracleEqual){differentialFailures++;console.error("distance differential",i,res);}
}
for(let i=0;i<100;i++){
  const nodes=["a","b","c","d"],edges=[];
  for(let j=0;j<8;j++){
    const n=1+random(4);
    edges.push({from:nodes[random(4)],to:nodes[random(4)],s:random(9-n),t:random(9-n),n,reverse:random(2)===0});
  }
  const lo=random(7),hi=lo+1+random(8-lo);
  const res=bitCheck({edges,source:nodes[random(4)],target:nodes[random(4)],lo,hi,depth:1+random(5),direction:random(2)===0?"forward":"reverse"});
  if(!res.oracleEqual){differentialFailures++;console.error("bit differential",i,res);}
}
console.log(`${200-differentialFailures}/200 seeded differential comparisons matched`);
if(differentialFailures)process.exitCode=1;
