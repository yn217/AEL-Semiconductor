import assert from 'node:assert/strict'
import {createSvContextCache} from '../viewer/features/spec-rtl/source-window.mjs'

const file={id:'RTL',hash:'v1'}, calls=[]
const retainedCalls=[]
const retained=createSvContextCache(async(f,line)=>{
  retainedCalls.push([f.hash,line]);return {block:line%2===0,string:false}
})
for(let line=1;line<=30;line++)await retained.read(file,line)
for(let line=1;line<=30;line++)assert.equal((await retained.read(file,line)).block,line%2===0)
assert.equal(retainedCalls.length,30)
await retained.read({...file,hash:'v2'},1)
assert.equal(retainedCalls.length,31)
let finish
const cache=createSvContextCache((f,line,signal)=>{
  calls.push([f.hash,line,signal])
  return new Promise((resolve,reject)=>{finish={resolve,reject}})
},{maxEntries:2,maxPending:1})

cache.warm(file,10)
cache.warm(file,20)
assert.equal(calls.length,1)
const controller=new AbortController()
const cancelled=cache.read(file,10,controller.signal)
const waiting=cache.read(file,10)
controller.abort()
await assert.rejects(cancelled,{name:'AbortError'})
finish.resolve({block:true})
assert.deepEqual(await waiting,{block:true})
assert.deepEqual(await cache.read(file,10),{block:true})
assert.equal(calls.length,1)
await assert.rejects(cache.read(file,10,controller.signal),{name:'AbortError'})

const newer=cache.read({...file,hash:'v2'},10)
assert.equal(calls.length,2)
finish.resolve({block:false});await newer
const third=cache.read(file,30)
finish.resolve({string:true});await third
const evicted=cache.read(file,10)
assert.equal(calls.length,4)
finish.resolve({block:false});await evicted

cache.warm(file,40)
finish.reject(Error('prefetch failed'))
await new Promise(resolve=>setTimeout(resolve,0))
const retry=cache.read(file,40)
finish.resolve({recovered:true})
assert.deepEqual(await retry,{recovered:true})

const flights=[]
const shared=createSvContextCache((file,line,signal)=>new Promise((resolve,reject)=>{
  flights.push({signal,resolve,reject})
}))
const firstController=new AbortController(), secondController=new AbortController()
const first=shared.read(file,100,firstController.signal)
const second=shared.read(file,100,secondController.signal)
assert.equal(flights.length,1)
firstController.abort()
await assert.rejects(first,{name:'AbortError'})
assert.equal(flights[0].signal.aborted,false)
secondController.abort()
await assert.rejects(second,{name:'AbortError'})
assert.equal(flights[0].signal.aborted,true)
const replacement=shared.read(file,100)
assert.equal(flights.length,2)
flights[0].resolve({stale:true})
flights[1].resolve({fresh:true})
assert.deepEqual(await replacement,{fresh:true})
assert.deepEqual(await shared.read(file,100),{fresh:true})
console.log('SV context cache: PASS')
