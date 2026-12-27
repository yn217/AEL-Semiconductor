import assert from 'node:assert/strict'
import {createTraceSourceIndex,traceEndpointGroups} from '../viewer/rendering/trace-edges.mjs'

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
  get refs(){refReads++;return [{node:{id:i===9999?'REQ':'OTHER'},t:{id:'T'+i,reviewState:'approved'}}]}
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
assert.equal(refReads,targets.length+2,'spatial indexing reads only visible references')
const cancelledTargets=createTraceSourceIndex(lookup,{
  yieldControl:()=>new Promise(resolve=>pauses.push(resolve)),onReady:()=>targetEvents.push(['unexpected'])
})
cancelledTargets.targets(targets,'REQ');cancelledTargets.dispose();pauses.shift()()
await new Promise(resolve=>setImmediate(resolve))
assert.equal(refReads,targets.length+2,'cancelled indexing does not read references')
assert.deepEqual(targetEvents,[['start',1],['ready',0],['start',1],['ready',0]])
// A composite requirement must not rescan unrelated links that overlap its
// visible RTL lines. Include a child and a cyclic, unrelated hierarchy.
{
  let reads=0
  const nodes=new Map([['CHILD',{id:'CHILD',parent:'ROOT'}],['LOOP',{id:'LOOP',parent:'LOOP'}]])
  const overlap=Array.from({length:10000},(_,i)=>({
    anchor:{id:'A'+i,artifact:'RTL',snapshot:{span:{startLine:1,endLine:1}}},
    get refs(){reads++;return [{node:{id:i===9999?'CHILD':'LOOP'},t:{id:'T'+i,reviewState:'approved'}}]}
  }))
  const scoped=createTraceSourceIndex(id=>nodes.get(id),{
    yieldControl:()=>new Promise(resolve=>pauses.push(resolve)),onReady:()=>{}
  })
  const window={first:1,last:1}
  assert.deepEqual(scoped.windowTargets(overlap,'RTL',window,'ROOT'),[])
  assert.equal(reads,0)
  while(pauses.length){pauses.shift()();await new Promise(resolve=>setImmediate(resolve))}
  assert.equal(reads,0,'spatial indexing does not inspect references')
  // Dense windows build a filtered index cooperatively after the first query.
  assert.deepEqual([...scoped.windowTargets(overlap,'RTL',window,'ROOT')],[])
  while(pauses.length){pauses.shift()();await new Promise(resolve=>setImmediate(resolve))}
  const builtReads=reads
  assert.equal(builtReads,overlap.length+512,'one bounded query followed by one cooperative index build')
  assert.deepEqual([...scoped.windowTargets(overlap,'RTL',window,'ROOT')].map(t=>t.anchor.id),['A9999'])
  assert.equal(reads,builtReads,'dense index reuses filtered references')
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
  assert.deepEqual([...index.windowTargets(targets,'RTL',{first:1,last:1},'REQ')],[])
  while(pauses.length){pauses.shift()();await new Promise(resolve=>setImmediate(resolve))}
  assert.deepEqual([...index.windowTargets(targets,'RTL',{first:1,last:1},'REQ')][0].refs,[ref])
  assert.deepEqual([...index.windowTargets(targets,'RTL',{first:1,last:1},'REQ',true)],[])
  while(pauses.length){pauses.shift()();await new Promise(resolve=>setImmediate(resolve))}
  assert.deepEqual([...index.windowTargets(targets,'RTL',{first:1,last:1},'REQ',true)][0].refs,[ref,other])
}
// A dense destination with thousands of proposed traces must not rescan
// those references on each approved-only redraw.
{
  let reads=0
  const owner={id:'REQ',sourceAnchors:['S']}
  const source={id:'S',artifact:'SPEC',valid:true,snapshot:{span:{startLine:1,endLine:1}}}
  const dest={id:'D',artifact:'RTL',valid:true,snapshot:{span:{startLine:1,endLine:1}}}
  const refs=Array.from({length:10000},(_,i)=>({node:owner,
    get t(){reads++;return {id:'P'+i,reviewState:'proposed'}}}))
  refs.push({node:owner,t:{id:'APPROVED',reviewState:'approved'}})
  const targets=[{anchor:dest,refs}]
  let ready
  const index=createTraceSourceIndex(id=>id==='S'?source:null,{
    yieldControl:async()=>{},onReady:()=>ready?.()
  })
  const window={first:1,last:1}
  const options={artifact:'RTL',destinationWindow:window,sourceIndex:index}
  const prepared=new Promise(resolve=>ready=resolve)
  assert.equal(traceEndpointGroups({targets},owner,()=>null,options).groups.length,0)
  await prepared
  const filtered=new Promise(resolve=>ready=resolve)
  assert.equal(traceEndpointGroups({targets},owner,()=>null,options).groups.length,0)
  await filtered
  reads=0
  for(let i=0;i<100;i++)assert.equal(traceEndpointGroups({targets},owner,()=>null,options).groups[0].trace,'APPROVED')
  assert.equal(reads,0)
  index.dispose()
}
// Switching artifacts and roots reuses the artifact grouping. Unrelated
// targets must not be read again after the initial grouping pass.
{
  const anchorReads=new Uint32Array(10000), refReads=new Uint32Array(10000)
  const targets=Array.from({length:10000},(_,i)=>({
    get anchor(){anchorReads[i]++;return {id:'A'+i,artifact:'RTL-'+(i%100),
      snapshot:{span:{startLine:i+1,endLine:i+1,endColumn:2}}}},
    get refs(){refReads[i]++;return [{node:{id:'REQ'},t:{id:'T'+i,reviewState:'approved'}}]}
  }))
  let ready
  const index=createTraceSourceIndex(()=>null,{yieldControl:async()=>{},onReady:()=>ready?.()})
  const prepare=async(artifact,root)=>{
    const done=new Promise(resolve=>ready=resolve)
    assert.deepEqual(index.windowTargets(targets,artifact,{first:1,last:10000},root),[])
    await done
    return [...index.windowTargets(targets,artifact,{first:1,last:10000},root)]
  }
  assert.equal((await prepare('RTL-0','REQ')).length,100)
  anchorReads.fill(0);refReads.fill(0)
  assert.equal((await prepare('RTL-1','REQ')).length,100)
  for(let i=0;i<10000;i++)if(i%100!==1){
    assert.equal(anchorReads[i],0);assert.equal(refReads[i],0)
  }
  index.dispose()
}
// Many moderately dense visible rows must not multiply the synchronous
// per-row reference budget. The filtered index completes cooperatively.
{
  let stateReads=0
  const targets=Array.from({length:200},(_,i)=>({
    anchor:{id:'D'+i,artifact:'RTL',snapshot:{span:{startLine:1,endLine:1}}},
    refs:Array.from({length:32},(_,j)=>({node:{id:'REQ'},t:{id:`T${i}-${j}`,
      get reviewState(){stateReads++;return i===199&&j===31?'approved':'proposed'}}}))
  }))
  const index=createTraceSourceIndex(()=>null,{
    yieldControl:()=>new Promise(resolve=>pauses.push(resolve)),onReady:()=>{}
  })
  const window={first:1,last:1}
  const drain=async()=>{while(pauses.length){pauses.shift()();await new Promise(resolve=>setImmediate(resolve))}}
  assert.deepEqual(index.windowTargets(targets,'RTL',window,'REQ'),[])
  await drain()
  assert.deepEqual([...index.windowTargets(targets,'RTL',window,'REQ')],[])
  assert.equal(stateReads,2048,'synchronous reference filtering is bounded')
  await drain()
  assert.equal(stateReads,2048+200*32,'remaining filtering runs in the cooperative build')
  assert.deepEqual([...index.windowTargets(targets,'RTL',window,'REQ')].map(t=>t.anchor.id),['D199'])
  assert.equal(stateReads,2048+200*32,'cached queries do not rescan references')
  index.dispose()
}
console.log('Cooperative trace source and target indexes: PASS')
