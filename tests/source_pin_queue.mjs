import assert from 'node:assert/strict'
import {createSourcePinQueue} from '../viewer/state/source-pin-queue.mjs'

assert.throws(()=>createSourcePinQueue(0),RangeError)
const queue=createSourcePinQueue(2), starts=[], controls=new Map()
const send=key=>()=>new Promise((resolve,reject)=>{
  starts.push(key);controls.set(key,{resolve,reject})
})
const a=queue.run('a',send('a')), duplicate=queue.run('a',()=>{throw Error('duplicate')})
const b=queue.run('b',send('b')), c=queue.run('c',send('c'))
assert.equal(a,duplicate)
await Promise.resolve()
assert.deepEqual(starts,['a','b'])
controls.get('a').resolve('saved')
assert.equal(await a,'saved')
await Promise.resolve()
assert.deepEqual(starts,['a','b','c'])
controls.get('b').reject(Error('failed'))
await assert.rejects(b,/failed/)
controls.get('c').resolve('done')
assert.equal(await c,'done')
await assert.rejects(queue.run('b',()=>{throw Error('retry failed')}),/retry failed/)
assert.equal(await queue.run('b',()=> 'retry saved'),'retry saved')
console.log('Source pin queue: PASS')
