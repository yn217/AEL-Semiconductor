import test from 'node:test'
import assert from 'node:assert/strict'
import {createSharedReads} from '../viewer/services/wait-for-shared.mjs'

test('one cancelled consumer does not cancel another',async()=>{
  const reads=createSharedReads(2), first=new AbortController()
  let finish, transport, calls=0
  const load=signal=>{calls++;transport=signal;return new Promise(resolve=>{finish=resolve})}
  const a=reads.run('A',load,first.signal), b=reads.run('A',load)
  await Promise.resolve()
  first.abort()
  await assert.rejects(a,{name:'AbortError'})
  assert.equal(transport.aborted,false)
  finish('window')
  assert.equal(await b,'window')
  assert.equal(calls,1)
})

test('clear cancels consumers and abandoned transports retain their slot until settled',async()=>{
  const reads=createSharedReads(1)
  let finish
  const pending=reads.run('A',()=>new Promise(resolve=>{finish=resolve}))
  await Promise.resolve()
  reads.clear()
  await assert.rejects(pending,{name:'AbortError'})
  await assert.rejects(reads.run('B',()=>1),/limit/)
  finish(1)
  await Promise.resolve();await Promise.resolve()
  assert.equal(await reads.run('B',()=>2),2)
})

test('bounded queue shares queued keys and skips cancelled work in FIFO order',async()=>{
  const reads=createSharedReads(1,2), cancel=new AbortController(), order=[]
  let release
  const a=reads.run('A',()=>{order.push('A');return new Promise(resolve=>{release=resolve})})
  const b=reads.run('B',()=>{order.push('B')},cancel.signal)
  const c=reads.run('C',()=>{order.push('C');return 3})
  const shared=reads.run('C',()=>{throw Error('duplicate')})
  await assert.rejects(reads.run('D',()=>4),/limit/)
  cancel.abort()
  await assert.rejects(b,{name:'AbortError'})
  release(1)
  assert.equal(await a,1)
  assert.equal(await c,3)
  assert.equal(await shared,3)
  assert.deepEqual(order,['A','C'])
})

test('deadline cancels queued and active consumers without starting expired work',async()=>{
  const reads=createSharedReads(1,2,20), started=[]
  const a=reads.run('A',()=>{started.push('A');return new Promise(()=>{})})
  const b=reads.run('B',()=>{started.push('B')})
  await Promise.all([assert.rejects(a,{name:'TimeoutError'}),assert.rejects(b,{name:'TimeoutError'})])
  assert.deepEqual(started,['A'])
  reads.clear()
})
