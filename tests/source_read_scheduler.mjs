import assert from 'node:assert/strict'
import {createSourceReadScheduler,createSourceRowLoader} from '../viewer/features/spec-rtl/source-window.mjs'

const tick=()=>new Promise(resolve=>setTimeout(resolve,0))
const scheduler=createSourceReadScheduler({limit:2,backgroundLimit:1,maxQueued:2})
const calls=[]
function submit(name,background=false){
  const controller=new AbortController()
  const ticket=scheduler.schedule(()=>new Promise(resolve=>calls.push({name,resolve})),controller.signal,background)
  return {...ticket,controller}
}
const a=submit('a',true), b=submit('b',true), c=submit('c',true)
const d=submit('d') // starts immediately in the foreground slot
const e=submit('e') // displaces the most recent queued speculative read
await assert.rejects(c.promise,/displaced/)
assert.deepEqual(calls.map(c=>c.name),['a','d'])
b.promote() // a promoted queued request is foreground, in arrival order
calls[1].resolve('d');await d.promise;await tick()
assert.deepEqual(calls.map(c=>c.name),['a','d','b'])
calls[2].resolve('b');await b.promise;await tick()
assert.deepEqual(calls.map(c=>c.name),['a','d','b','e'])
calls[0].resolve('a');calls[3].resolve('e')
await Promise.all([a.promise,e.promise])

// Aborting a running transport does not free its slot before it settles.
await tick()
const x=submit('x'), y=submit('y'), z=submit('z')
x.controller.abort();await tick()
assert.equal(calls.at(-1).name,'y')
calls.find(c=>c.name==='x').resolve('x');await x.promise;await tick()
assert.equal(calls.at(-1).name,'z')
calls.find(c=>c.name==='y').resolve('y');calls.find(c=>c.name==='z').resolve('z')
await Promise.all([y.promise,z.promise])

// Navigation must start even while speculative source reads are outstanding.
const transports=[]
const loader=createSourceRowLoader({has:()=>false,set(){}},(url,signal)=>new Promise(resolve=>
  transports.push({url,signal,resolve})))
const warms=['1','2','3'].map(url=>loader.warm(url))
const navigation=loader.read('selected')
assert.deepEqual(transports.map(t=>t.url),['1','2','3','selected'])
for(const transport of transports)transport.resolve({status:200,rows:[transport.url]})
assert.equal((await navigation).rows[0],'selected')
await Promise.all(warms)
console.log('Source read scheduler: PASS')

// Queue time and transport time are separate, bounded to metadata only.
{
  let now=0,release
  const timings=[]
  const measured=createSourceReadScheduler({limit:1,backgroundLimit:1,clock:()=>now,
    onTiming:event=>timings.push(event)})
  const signal=new AbortController().signal
  const first=measured.schedule(()=>new Promise(resolve=>{release=resolve}),signal,true)
  const second=measured.schedule(()=>Promise.resolve('private source'),signal)
  now=12;release();await first.promise;await second.promise;await tick()
  assert.deepEqual(timings.map(({phase,outcome,background,ms})=>[phase,outcome,background,ms]),[
    ['queue','started',true,0],['transport','completed',true,12],
    ['queue','started',false,12],['transport','completed',false,0]])
  assert.ok(timings.every(event=>Object.keys(event).length===4))
}

// Sustained interactive reads cannot starve a queued speculative read.
{
  const scheduler=createSourceReadScheduler({limit:1,backgroundLimit:1,foregroundBurst:2})
  const signal=new AbortController().signal,order=[]
  let release
  const first=scheduler.schedule(()=>new Promise(resolve=>{release=resolve}),signal)
  const warm=scheduler.schedule(()=>{order.push('warm')},signal,true)
  const jobs=Array.from({length:5},(_,i)=>scheduler.schedule(()=>{order.push(i)},signal))
  release()
  await Promise.all([first.promise,warm.promise,...jobs.map(j=>j.promise)])
  assert.deepEqual(order.slice(0,3),[0,'warm',1])
}
