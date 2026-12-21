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
let refReads=0
const targets=Array.from({length:10000},(_,i)=>({
  anchor:{id:'D'+i,artifact:'RTL',snapshot:{span:{startLine:i+1,endLine:i+1}}},
  get refs(){refReads++;return [{node:{id:i===9999?'REQ':'OTHER'}}]}
}))
const targetEvents=[]
const targetIndex=createTraceSourceIndex(lookup,{
  yieldControl:()=>new Promise(resolve=>pauses.push(resolve)),
  onStart:n=>targetEvents.push(['start',n]),onReady:n=>targetEvents.push(['ready',n])
})
assert.deepEqual(targetIndex.targets(targets,'REQ'),[])
assert.equal(refReads,0)
while(pauses.length){
  pauses.shift()()
  await new Promise(resolve=>setImmediate(resolve))
}
assert.deepEqual(targetEvents,[['start',1],['ready',0]])
assert.equal(refReads,targets.length)
assert.equal(targetIndex.targets(targets,'REQ')[0].anchor.id,'D9999')
assert.equal(refReads,targets.length)
assert.deepEqual(targetIndex.windowTargets(targets,'RTL',{first:9999,last:10000}),[])
while(pauses.length){
  pauses.shift()()
  await new Promise(resolve=>setImmediate(resolve))
}
assert.deepEqual([...targetIndex.windowTargets(targets,'RTL',{first:9999,last:10000})]
  .map(t=>t.anchor.id),['D9998','D9999'])
const cancelledTargets=createTraceSourceIndex(lookup,{
  yieldControl:()=>new Promise(resolve=>pauses.push(resolve)),onReady:()=>targetEvents.push(['unexpected'])
})
cancelledTargets.targets(targets,'REQ');cancelledTargets.dispose();pauses.shift()()
await new Promise(resolve=>setImmediate(resolve))
assert.equal(refReads,targets.length)
assert.deepEqual(targetEvents,[['start',1],['ready',0],['start',1],['ready',0]])
// A composite requirement must not rescan unrelated links that overlap its
// visible RTL lines. Include a child and a cyclic, unrelated hierarchy.
{
  let reads=0
  const nodes=new Map([['CHILD',{id:'CHILD',parent:'ROOT'}],['LOOP',{id:'LOOP',parent:'LOOP'}]])
  const overlap=Array.from({length:10000},(_,i)=>({
    anchor:{id:'A'+i,artifact:'RTL',snapshot:{span:{startLine:1,endLine:1}}},
    get refs(){reads++;return [{node:{id:i===9999?'CHILD':'LOOP'}}]}
  }))
  const scoped=createTraceSourceIndex(id=>nodes.get(id),{
    yieldControl:()=>new Promise(resolve=>pauses.push(resolve)),onReady:()=>{}
  })
  const window={first:1,last:1}
  assert.deepEqual(scoped.windowTargets(overlap,'RTL',window,'ROOT'),[])
  assert.equal(reads,0)
  while(pauses.length){pauses.shift()();await new Promise(resolve=>setImmediate(resolve))}
  assert.equal(reads,overlap.length)
  assert.deepEqual([...scoped.windowTargets(overlap,'RTL',window,'ROOT')].map(t=>t.anchor.id),['A9999'])
  assert.equal(reads,overlap.length)
}
// One destination can contain a very large number of repeated references.
// It must take the cooperative path and retain only distinct visual traces.
{
  const ref={node:{id:'REQ'},t:{id:'T',reviewState:'approved'}}
  const other={node:{id:'REQ'},t:{id:'T2',reviewState:'proposed'}}
  const targets=[{anchor:{id:'A',artifact:'RTL',snapshot:{span:{startLine:1,endLine:1}}},
    refs:[...Array(10000).fill(ref),other]}]
  const index=createTraceSourceIndex(()=>null,{
    yieldControl:()=>new Promise(resolve=>pauses.push(resolve)),onReady:()=>{}
  })
  assert.deepEqual(index.targets(targets,'REQ'),[])
  while(pauses.length){pauses.shift()();await new Promise(resolve=>setImmediate(resolve))}
  assert.deepEqual(index.targets(targets,'REQ')[0].refs,[ref,other])
  assert.deepEqual(index.windowTargets(targets,'RTL',{first:1,last:1},'REQ'),[])
  while(pauses.length){pauses.shift()();await new Promise(resolve=>setImmediate(resolve))}
  assert.deepEqual([...index.windowTargets(targets,'RTL',{first:1,last:1},'REQ')][0].refs,[ref,other])
}
console.log('Cooperative trace source and target indexes: PASS')
