// Synthetic reference; not actual SMT, RTL execution, POR proof or persistence.
import {readFileSync} from 'node:fs';
function ordinal(c){
  try{
    const rs=c.radices.map(BigInt);
    if(rs.some(r=>r<0n))return {state:"invalid"};
    const total=rs.reduce((a,b)=>a*b,1n);
    if(c.ordinal===undefined)return {state:"count",total:total.toString()};
    let x=BigInt(c.ordinal);
    if(x<0n||x>=total)return {state:"out_of_range",total:total.toString()};
    const tuple=Array(rs.length);
    for(let i=rs.length-1;i>=0;i--){tuple[i]=(x%rs[i]).toString();x/=rs[i];}
    let rank=0n;for(let i=0;i<rs.length;i++)rank=rank*rs[i]+BigInt(tuple[i]);
    const p=c.prefixLength??0;
    if(!Number.isInteger(p)||p<0||p>rs.length)return {state:"invalid"};
    let prefixRank=0n;for(let i=0;i<p;i++)prefixRank=prefixRank*rs[i]+BigInt(tuple[i]);
    const size=rs.slice(p).reduce((a,b)=>a*b,1n);
    return {state:"ok",total:total.toString(),tuple,rank:rank.toString(),range:[(prefixRank*size).toString(),((prefixRank+1n)*size).toString()]};
  }catch(e){return {state:"invalid"};}
}
function prune(c){
  // CNF literal ±(index+1), partial clause contradiction is sound for these fully specified Boolean domains.
  const N=2**c.n,solutions=[],pruned=[],pending=[];
  let visited=0;
  function conflict(prefix){return c.clauses.some(cl=>cl.every(l=>Math.abs(l)<=prefix.length&&prefix[Math.abs(l)-1]!==Number(l>0)));}
  function walk(prefix,start,size){
    if(visited>=c.budget){pending.push([start,start+size]);return;}
    visited++;
    if(conflict(prefix)){pruned.push([start,start+size]);return;}
    if(size===1){solutions.push(start);return;}
    walk([...prefix,0],start,size/2);walk([...prefix,1],start+size/2,size/2);
  }
  walk([],0,N);
  const oracle=[];
  for(let x=0;x<N;x++){
    const vals=Array.from({length:c.n},(_,i)=>(x>>(c.n-i-1))&1);
    if(c.clauses.every(cl=>cl.some(l=>vals[Math.abs(l)-1]===Number(l>0))))oracle.push(x);
  }
  const prunedCount=pruned.reduce((s,[a,b])=>s+b-a,0),pendingCount=pending.reduce((s,[a,b])=>s+b-a,0);
  const coverage=new Set([...solutions,
    ...pruned.flatMap(([a,b])=>Array.from({length:b-a},(_,i)=>a+i)),
    ...pending.flatMap(([a,b])=>Array.from({length:b-a},(_,i)=>a+i))]);
  const valid=solutions.every(x=>oracle.includes(x))&&pruned.every(([a,b])=>!oracle.some(x=>x>=a&&x<b))&&coverage.size===N&&solutions.length+prunedCount+pendingCount===N&&
    (pendingCount>0||JSON.stringify(solutions)===JSON.stringify(oracle));
  return {state:pendingCount?"partial":solutions.length?"complete":"empty_or_inconsistent",solutions,pruned:prunedCount,pending:pendingCount,oracleEqual:valid};
}
function gap(c){
  // Interval subtraction over known finite range; input intervals are half-open and approved flags are prechecked.
  if(c.scope!==c.patternScope)return {status:"stale",gaps:[]};
  const lo=BigInt(c.domain[0]),hi=BigInt(c.domain[1]);
  if(hi<=lo)return {status:"empty_or_inconsistent",gaps:[]};
  const usable=c.coverage.filter(x=>x.approved&&x.checkpoint===c.checkpoint&&x.phase===c.phase);
  const ranges=usable.map(x=>[BigInt(x.start),BigInt(x.end)]).filter(([a,b])=>b>a&&b>lo&&a<hi).map(([a,b])=>[a<lo?lo:a,b>hi?hi:b]).sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0);
  let pos=lo;const gaps=[];
  for(const [a,b] of ranges){if(a>pos)gaps.push([pos.toString(),a.toString()]);if(b>pos)pos=b;}
  if(pos<hi)gaps.push([pos.toString(),hi.toString()]);
  if(gaps.length)return {status:c.complete?"gap_candidate":"provisional_gap",gaps};
  return {status:c.complete?"no_gap_scoped":"unknown",gaps:[]};
}
function twise(c){
  const N=2**c.n,selected=new Set(c.selected);
  const subsets=[];
  function rec(start,indices){if(indices.length===c.t){subsets.push(indices);return;}for(let i=start;i<c.n;i++)rec(i+1,[...indices,i]);}
  rec(0,[]);
  const seen=new Set();
  for(const x of selected)for(const idx of subsets){const pattern=idx.map(i=>(x>>(c.n-i-1))&1).join("");seen.add(idx.join(",")+":"+pattern);}
  return {tCovered:seen.size,tTotal:subsets.length*2**c.t,fullCovered:selected.size,fullTotal:N};
}
function sequence(c){
  // Simplified occupancy and monitor "two consecutive accepted writes"; no claim about full FIFO behavior.
  function step(s,event){
    const [occ,prev,hit]=s;
    const wa=event.includes("W")&&occ<c.capacity;
    const ra=event.includes("R")&&occ>0;
    const reset=event==="Z";
    return reset?[0,false,hit]:[occ+Number(wa)-Number(ra),wa,hit||(prev&&wa)];
  }
  const initial=[c.initial,false,false];
  let cur=new Map([[JSON.stringify(initial),1]]);
  for(let i=0;i<c.h;i++){
    const next=new Map();
    for(const [key,count] of cur)for(const event of c.events){
      const id=JSON.stringify(step(JSON.parse(key),event));next.set(id,(next.get(id)??0)+count);
    }
    cur=next;
  }
  // Independent enumeration using explicit trace list and separately written transition/monitor logic.
  let traces=[[]];for(let i=0;i<c.h;i++)traces=traces.flatMap(t=>c.events.map(a=>[...t,a]));
  const truth=new Map();
  for(const t of traces){
    let occ=c.initial,lastWrite=false,hit=false;
    for(const event of t){
      if(event==="Z"){occ=0;lastWrite=false;continue;}
      const write=(event==="W"||event==="WR")&&occ!==c.capacity;
      const read=(event==="R"||event==="WR")&&occ!==0;
      if(lastWrite&&write)hit=true;
      occ+=(write?1:0)-(read?1:0);lastWrite=write;
    }
    const key=JSON.stringify([occ,lastWrite,hit]);truth.set(key,(truth.get(key)??0)+1);
  }
  const counts=[...cur.values()].reduce((a,b)=>a+b,0);
  const hits=[...cur.entries()].filter(([key])=>JSON.parse(key)[2]).reduce((s,[,n])=>s+n,0);
  const oracleEqual=cur.size===truth.size&&[...cur].every(([k,v])=>truth.get(k)===v);
  return {represented:counts,states:cur.size,hits,oracleEqual};
}
function reduction(c){
  if(c.scope!==c.proofScope)return "stale";
  if(!c.approvedAssumptions||!c.proofValidated||!c.nonemptyBase)return "keep_all";
  if(!c.preservesObligations||!c.preservesObservations||!c.preservesIdentity||!c.preservesTime)return "keep_all";
  if(c.kindOfReduction==="prefix_unsat")return c.monotone&&c.source==="spec_model"&&c.refusalFamilyRetained?"prune_candidate":"keep_all";
  if(c.kindOfReduction==="symmetry")return c.priorityPreserved&&c.mappingValidated?"representative_candidate":"keep_all";
  if(c.kindOfReduction==="por")return c.independent&&c.intermediatePreserved&&c.livenessScopeKnown?"representative_candidate":"keep_all";
  if(c.kindOfReduction==="state_merge")return c.pendingPreserved&&c.historyPreserved&&c.remainingBoundMatch?"representative_candidate":"keep_all";
  return "keep_all";
}
const functions={ordinal,prune,gap,twise,sequence,reduction};
const cases=JSON.parse(readFileSync(new URL("./combination-fast-exploration-vectors.json",import.meta.url),"utf8")).cases;
let failures=0;
for(const c of cases){const actual=functions[c.kind](c);if(JSON.stringify(actual)!==JSON.stringify(c.expected)){failures++;console.error(c.id,actual,c.expected);}}
console.log(`${cases.length-failures}/${cases.length} synthetic vectors passed`);if(failures)process.exitCode=1;
// Fixed deterministic differential sample; not exhaustive proof or performance measurement.
let seed=148;
function random(n){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return (seed>>>8)%n;}
let differentialFailures=0;
for(let i=0;i<100;i++){
  const n=2+random(6),clauses=[];
  for(let j=0;j<random(8)+1;j++){
    const clause=[];for(let k=0;k<random(3)+1;k++)clause.push((1+random(n))*(random(2)?1:-1));clauses.push(clause);
  }
  const result=prune({n,clauses,budget:1+random(2**(n+1))});
  if(!result.oracleEqual){differentialFailures++;console.error("prefix differential",i,result);}
}
for(let i=0;i<100;i++){
  const capacity=1+random(4),h=random(5),initial=random(capacity+1);
  const result=sequence({capacity,h,initial,events:["W","R","WR","Z","I"].slice(0,2+random(4))});
  if(!result.oracleEqual){differentialFailures++;console.error("monitor differential",i,result);}
}
console.log(`${200-differentialFailures}/200 seeded differential comparisons matched`);
if(differentialFailures)process.exitCode=1;
