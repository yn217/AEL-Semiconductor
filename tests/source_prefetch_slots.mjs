import assert from 'node:assert/strict'
import {createPrefetchSlots,createSourceRowLoader} from '../viewer/features/spec-rtl/source-window.mjs'

const tick=()=>new Promise(resolve=>setTimeout(resolve,0))
const slots=createPrefetchSlots(1)
let signal,finish
assert.equal(slots.run('a',s=>{signal=s;return new Promise(r=>{finish=r})}),true)
await tick()
assert.equal(slots.run('b',()=>{}),false)
slots.cancel()
assert.equal(signal.aborted,true)
assert.equal(slots.size,0)
let release
assert.equal(slots.run('a',()=>new Promise(r=>{release=r})),true)
finish()
await tick()
assert.equal(slots.size,1)
release()
await tick()
assert.equal(slots.size,0)

// A foreground consumer keeps a shared request alive after prefetch cancellation.
let transport,complete
const reads=createSourceRowLoader({has:()=>false},(_,s)=>{
  transport=s
  return new Promise(r=>{complete=r})
})
let warm
slots.run('shared',s=>{warm=reads.read('url',s).catch(e=>e.name);return warm})
await tick()
const foreground=reads.read('url',new AbortController().signal)
slots.cancel()
assert.equal(await warm,'AbortError')
assert.equal(transport.aborted,false)
complete('source')
assert.equal(await foreground,'source')
