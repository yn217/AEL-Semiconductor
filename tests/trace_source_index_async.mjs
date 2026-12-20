import assert from 'node:assert/strict'
import {createTraceSourceIndex} from '../viewer/trace-edges.mjs'

const ids=Array.from({length:10000},(_,i)=>'S'+i)
const owner={sourceAnchors:ids}, pauses=[], events=[]
let reads=0
const lookup=id=>{
  reads++
  const line=Number(id.slice(1))+1
  return {id,valid:true,artifact:'SPEC',snapshot:{span:{startLine:line,endLine:line}}}
}
const index=createTraceSourceIndex(lookup,{
  yieldControl:()=>new Promise(resolve=>pauses.push(resolve)),
  onStart:n=>events.push(['start',n]),onReady:n=>events.push(['ready',n])
})
const window={first:9000,last:9000}
assert.deepEqual(index(owner,'SPEC',window),[])
assert.equal(reads,0)
assert.deepEqual(index(owner,'SPEC',window),[])
assert.deepEqual(events,[['start',1]])
while(pauses.length){
  pauses.shift()()
  await new Promise(resolve=>setImmediate(resolve))
}
assert.deepEqual(events,[['start',1],['ready',0]])
assert.equal(reads,ids.length)
assert.deepEqual([...index(owner,'SPEC',window)].map(a=>a.id),['S8999'])
assert.equal(reads,ids.length)

const cancelled=createTraceSourceIndex(lookup,{
  yieldControl:()=>new Promise(resolve=>pauses.push(resolve)),onReady:()=>events.push(['unexpected'])
})
cancelled(owner,'SPEC',window)
cancelled.dispose()
pauses.shift()()
await new Promise(resolve=>setImmediate(resolve))
assert.equal(reads,ids.length)
assert.equal(events.length,2)
console.log('Cooperative trace source index: PASS')
