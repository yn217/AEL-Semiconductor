import assert from 'node:assert/strict'
import {nextGlobalSourcePage,nextBatchedGlobalSourcePage,rememberSourcePage} from '../viewer/features/spec-rtl/global-source-search.mjs'

// Saving a deep search does not copy its page history. Navigating back and
// branching must leave the saved position intact.
let history=null
for(let index=0;index<100000;index++)history=rememberSourcePage(history,{index})
const saved=history
history=rememberSourcePage(history.previous,{index:100001})
assert.equal(saved.position.index,99999)
assert.equal(history.previous,saved.previous)
let count=0
for(let page=saved;page;page=page.previous)count++
assert.equal(count,100000)

const files=['a','b','c','d','e'].map(id=>({id}))
let active=0, peak=0
async function read(file,position,signal){
  signal.throwIfAborted()
  active++;peak=Math.max(peak,active)
  await new Promise(resolve=>setTimeout(resolve,1))
  active--
  if(file.id==='c')return position.column===1?{items:[{line:1,column:1}],next:{line:1,column:5}}:
    {items:[{line:1,column:5}],next:null}
  if(file.id==='e')return {items:[{line:2,column:1}],next:null}
  return {items:[],next:null}
}
const signal=new AbortController().signal
let page=await nextGlobalSourcePage(files,{index:0,position:{line:1,column:1}},read,signal)
assert.equal(page.file.id,'c');assert.ok(peak<=3)
page=await nextGlobalSourcePage(files,page.next,read,signal)
assert.equal(page.items[0].column,5)
page=await nextGlobalSourcePage(files,page.next,read,signal)
assert.equal(page.file.id,'e');assert.equal(page.next,null)
const canceled=new AbortController();canceled.abort()
await assert.rejects(nextGlobalSourcePage(files,{index:0,position:{line:1,column:1}},read,canceled.signal),{name:'AbortError'})
let batches=0
const batched=await nextBatchedGlobalSourcePage({index:0},async cursor=>{
  batches++
  return cursor.index===0?{items:[],next:{index:32},index:32,total:70}:
    {file:{id:'found'},items:[{line:2,column:1}],next:{index:35},index:34,total:70}
},signal)
assert.equal(batches,2)
assert.equal(batched.file.id,'found')
await assert.rejects(nextBatchedGlobalSourcePage({index:0},()=>{throw Error('unexpected')},canceled.signal),{name:'AbortError'})
const start={index:0,position:{line:4,column:2}}
await assert.rejects(nextBatchedGlobalSourcePage(start,async()=>({items:[],next:start}),signal),/カーソル/)
await assert.rejects(nextBatchedGlobalSourcePage(start,async()=>({items:[1],
  next:{index:0,position:{line:3,column:9}}}),signal),/カーソル/)
await assert.rejects(nextGlobalSourcePage(files,start,async()=>({items:[],next:start.position}),signal),/カーソル/)
console.log('Global source search: PASS')
