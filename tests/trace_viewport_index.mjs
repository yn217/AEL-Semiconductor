import assert from 'node:assert/strict'
import {createTraceSourceIndex} from '../viewer/rendering/trace-edges.mjs'

const owners=new Map([['A',{id:'A'}],['B',{id:'B'}],['child',{id:'child',parent:'A'}]])
let reads=0,starts=0
const targets=Array.from({length:5000},(_,i)=>({
  anchor:{id:'D'+i,artifact:'RTL',valid:true,snapshot:{span:{startLine:i+1,startColumn:1,endLine:i+1,endColumn:4}}},
  get refs(){reads++;return [{node:owners.get(i%2?'B':'child'),t:{id:'T'+i,reviewState:'approved'}}]}
}))
const index=createTraceSourceIndex(id=>owners.get(id),{onStart:()=>starts++,onReady:()=>{},yieldControl:async()=>{}})
const window={first:2500,last:2501}
assert.deepEqual([...index.windowTargets(targets,'RTL',window,'A')],[])
while(index.state().pending)await new Promise(resolve=>setImmediate(resolve))
reads=0
assert.deepEqual([...index.windowTargets(targets,'RTL',window,'A')].map(t=>t.anchor.id),['D2500'])
assert.ok(reads<=2,'only viewport targets read')
assert.deepEqual([...index.windowTargets(targets,'RTL',window,'B')].map(t=>t.anchor.id),['D2499'])
assert.equal(starts,1,'changing root reuses the spatial index')
index.dispose()

const heavy={anchor:targets[0].anchor,refs:Array.from({length:5000},(_,i)=>({
  node:owners.get(i%2?'B':'child'),t:{id:'H'+i,reviewState:'approved'}}))}
const extra=Array.from({length:256},()=>({anchor:{artifact:'OTHER',snapshot:{span:{startLine:1,endLine:1}}},refs:[]}))
const heavyIndex=createTraceSourceIndex(id=>owners.get(id),{onReady:()=>{},yieldControl:async()=>{}})
const all=[heavy,...extra],one={first:1,last:1}
;[...heavyIndex.windowTargets(all,'RTL',one,'A')]
while(heavyIndex.state().pending)await new Promise(resolve=>setImmediate(resolve))
;[...heavyIndex.windowTargets(all,'RTL',one,'A')]
while(heavyIndex.state().pending)await new Promise(resolve=>setImmediate(resolve))
assert.equal([...heavyIndex.windowTargets(all,'RTL',one,'A')][0].refs.length,2500)
heavyIndex.dispose()

// Dense overlapping ranges switch to a cooperative root index instead of
// rescanning all unrelated links on every scroll.
const overlap=Array.from({length:3000},(_,i)=>({
  anchor:{artifact:'RTL',id:'O'+i,snapshot:{span:{startLine:1,endLine:100,startColumn:1,endColumn:4}}},
  refs:[{node:owners.get(i===2999?'child':'B'),t:{id:'T'+i,reviewState:'approved'}}]
}))
let denseStarts=0
const denseIndex=createTraceSourceIndex(id=>owners.get(id),{
  onStart:()=>denseStarts++,onReady:()=>{},yieldControl:async()=>{}})
;[...denseIndex.windowTargets(overlap,'RTL',{first:10,last:10},'A')]
while(denseIndex.state().pending)await new Promise(resolve=>setImmediate(resolve))
;[...denseIndex.windowTargets(overlap,'RTL',{first:10,last:10},'A')]
while(denseIndex.state().pending)await new Promise(resolve=>setImmediate(resolve))
assert.deepEqual([...denseIndex.windowTargets(overlap,'RTL',{first:50,last:50},'A')].map(t=>t.anchor.id),['O2999'])
assert.equal(denseStarts,2,'spatial and dense indexes only')
denseIndex.dispose()
