import assert from 'node:assert/strict'
import {waitForShared} from '../viewer/services/wait-for-shared.mjs'

let finish
const shared=new Promise(resolve=>{finish=resolve})
const controller=new AbortController()
const cancelled=waitForShared(shared,controller.signal)
const other=waitForShared(shared)
controller.abort()
await assert.rejects(cancelled,{name:'AbortError'})
finish('ready')
assert.equal(await other,'ready')
await assert.rejects(waitForShared(Promise.resolve('late'),controller.signal),{name:'AbortError'})
assert.equal(await waitForShared(Promise.resolve(3),new AbortController().signal),3)
