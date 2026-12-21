import assert from 'node:assert/strict'
import {createSourceLoadQueue} from '../viewer/source-load-queue.mjs'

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
console.log('Source load queue: PASS')
