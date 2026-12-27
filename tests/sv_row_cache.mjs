import assert from 'node:assert/strict'
import {createSvRowCache,createSharedSvAnalysis} from '../viewer/rendering/sv-lex-jobs.mjs'
import {svWindowAnalysis,packSvAnalysis,unpackSvAnalysis,renderSvSlice} from '../viewer/rendering/sv-lex.mjs'

let batches=0, lines=0
const cache=createSvRowCache(async(rows,state)=>{
  batches++;lines+=rows.length
  return unpackSvAnalysis(packSvAnalysis(svWindowAnalysis(rows,state)))
},{maxTexts:8,maxBytes:4096})
const escape=s=>s
async function check(rows,initial={}){
  const actual=await cache.prepare(rows,initial)
  const expected=svWindowAnalysis(rows,initial)
  assert.deepEqual(actual.states,expected.states)
  for(let i=0;i<rows.length;i++){
    assert.equal(renderSvSlice(rows[i],actual.tokens[i],0,rows[i].length,escape),
      renderSvSlice(rows[i],expected.tokens[i],0,rows[i].length,escape))
  }
}
await check(['module m;','/* open','logic a;','*/ assign a = 1;'])
const first=lines
await check(['/* open','logic a;','*/ assign a = 1;'])
assert.equal(lines,first)
await check(['logic a;'])
assert.equal(lines,first+1)
await check(['string s = "abc\\','continued";','endmodule'])
await check(['continued";','endmodule'],{string:true})
for(let i=0;i<30;i++)await check(['logic x'+i+';'])
assert.ok(cache.size<=8)
assert.ok(cache.bytes<=4096)
const aborted=new AbortController()
aborted.abort()
await assert.rejects(cache.prepare(['module m;'],{},aborted.signal),{name:'AbortError'})
cache.clear()
assert.equal(cache.size,0)
assert.equal(cache.bytes,0)
// A changed incoming comment state must not create one worker job per row
// merely because the same text was previously cached in normal state.
let commentBatches=0
const commentCache=createSvRowCache(async(rows,state)=>{
  commentBatches++
  return unpackSvAnalysis(packSvAnalysis(svWindowAnalysis(rows,state)))
})
const repeated=Array.from({length:120},(_,i)=>'logic signal_'+i+';')
await commentCache.prepare(repeated)
const beforeComment=commentBatches
const comment=await commentCache.prepare(repeated,{block:true})
assert.equal(commentBatches-beforeComment,1)
assert.deepEqual(comment.states,svWindowAnalysis(repeated,{block:true}).states)
let starts=0, finish, sharedSignal
const shared=createSharedSvAnalysis((_rows,_initial,signal)=>{
  starts++;sharedSignal=signal
  return new Promise(resolve=>{finish=resolve})
})
const window=['module m;'],cancel=new AbortController()
const firstUser=shared(window,{},cancel.signal),secondUser=shared(window,{})
await Promise.resolve()
cancel.abort()
await assert.rejects(firstUser,{name:'AbortError'})
assert.equal(sharedSignal.aborted,false)
finish('result')
assert.equal(await secondUser,'result')
assert.equal(starts,1)
const lastCancel=new AbortController()
const lastUser=shared(window,{},lastCancel.signal)
await Promise.resolve()
lastCancel.abort()
await assert.rejects(lastUser,{name:'AbortError'})
assert.equal(sharedSignal.aborted,true)
finish('discarded')
console.log('SV row cache passed',batches,'batches')
