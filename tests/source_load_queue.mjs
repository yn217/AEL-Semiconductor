import assert from 'node:assert/strict'
import {createSourceLoadQueue,supersedesSourceRequest} from '../viewer/state/source-load-queue.mjs'

const controller=new AbortController(), selection=[]
Object.assign(controller,{renderArt:'ART',renderActive:selection,renderPrimary:'ANC'})
assert.equal(supersedesSourceRequest(null,'ART',selection,'ANC'),false)
assert.equal(supersedesSourceRequest(controller,'ART',selection,'ANC'),false)
assert.equal(supersedesSourceRequest(controller,'ART',[],'ANC'),true)
assert.equal(supersedesSourceRequest(controller,'OTHER',selection,'ANC'),true)
assert.equal(supersedesSourceRequest(controller,'ART',selection,'OTHER'),true)
assert.equal(supersedesSourceRequest(controller,'ART',selection,'ANC',1),true)
assert.equal(supersedesSourceRequest(controller,'ART',selection,'ANC',null,{}),true)
controller.abort()
assert.equal(supersedesSourceRequest(controller,'OTHER',[]),false)

const queue=createSourceLoadQueue(), key=['artifact',{},'rev1']
let finish,starts=0
const start=()=>{starts++;return new Promise(resolve=>{finish=resolve})}
const first=queue.run('spec',key,start)
assert.equal(queue.run('spec',[...key],start),first)
assert.equal(starts,1)
const oldFinish=finish
const newer=queue.run('spec',['artifact',key[1],'rev2'],start)
assert.equal(starts,2)
oldFinish('old');assert.equal(await first,'old')
assert.equal(queue.run('spec',['artifact',key[1],'rev2'],start),newer)
finish('new');assert.equal(await newer,'new')
const jump=queue.run('spec',key,start,false)
const finishJump=finish
const nextJump=queue.run('spec',key,start,false)
assert.notEqual(jump,nextJump)
finishJump('jump');await jump
finish('next');await nextJump
queue.forget('spec')
await assert.rejects(queue.run('spec',key,()=>{throw Error('failed')}),/failed/)
assert.equal(await queue.run('spec',key,()=>42),42)
let nested,release
const outer=queue.run('spec',key,()=>{
  nested=queue.run('spec',['new'],()=>new Promise(resolve=>{release=resolve}))
  return 'outer'
})
assert.equal(await outer,'outer')
assert.equal(queue.run('spec',['new'],()=>assert.fail('duplicate nested load')),nested)
release('nested');assert.equal(await nested,'nested')
let shared
const same=queue.run('spec',key,()=>{
  shared=queue.run('spec',key,()=>assert.fail('duplicate synchronous load'))
  return 7
})
assert.equal(shared,same);assert.equal(await same,7)
console.log('Source load queue: PASS')
