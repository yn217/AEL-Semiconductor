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
