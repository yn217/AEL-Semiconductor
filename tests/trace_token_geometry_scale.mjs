// Synthetic DOM geometry calls for overlapping RTL trace endpoints.
import assert from 'node:assert/strict'
import {performance} from 'node:perf_hooks'
import {sourceRangePoint,createTextGeometry} from '../viewer/trace-edges.mjs'

const count=4096
const tokens=Array.from({length:count},(_,i)=>({dataset:{sourceStart:String(i)},
  node:{data:'a',x:i,parentElement:{closest:()=>false}}}))
const row={dataset:{sourceLine:'1'},classList:{contains:()=>true},querySelectorAll:()=>tokens}
globalThis.NodeFilter={SHOW_TEXT:4}
globalThis.MutationObserver=class{observe(){} disconnect(){} takeRecords(){return []}}
globalThis.getComputedStyle=()=>({whiteSpace:'pre',direction:'ltr'})
let reads=0
globalThis.document={
  createTreeWalker(group){let used=false;return {nextNode(){if(used)return null;used=true;return group.node}}},
  createRange(){return {selectNodeContents(node){this.node=node},setStart(node){this.node=node},setEnd(){},
    getBoundingClientRect(){reads++;return {left:this.node.x,right:this.node.x+1,top:0,bottom:1}},
    getClientRects(){return [{left:this.node.x,right:this.node.x+1,top:0,bottom:1}]}}}
}
const span={startLine:1,startColumn:1,endLine:1,endColumn:count+1}
function run(shared){
  const measure=shared?createTextGeometry():undefined, points=[]
  reads=0
  const start=performance.now()
  for(let i=0;i<128;i++)points.push(sourceRangePoint(row,span,{left:2000,right:2050,top:0,bottom:1},
    i%2?'left':'right',measure))
  return {points,reads,ms:performance.now()-start}
}
run(false) // Prepare the row text index before measuring either path.
const baseline=run(false),shared=run(true)
assert.deepEqual(shared.points,baseline.points)
assert.ok(shared.reads<baseline.reads)
process.stdout.write(JSON.stringify({scope:'Synthetic DOM geometry calls; browser layout excluded',tokens:count,
  endpoints:128,baselineReads:baseline.reads,sharedReads:shared.reads,
  baselineMs:baseline.ms,sharedMs:shared.ms,equivalent:true},null,2)+'\n')
