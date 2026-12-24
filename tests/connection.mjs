import assert from 'node:assert/strict'
import {request,setWritable,statusMode} from '../viewer/services/connection.mjs'

const snapshot={instanceId:'first',snapshotId:'same'}
assert.equal(statusMode(snapshot,{instanceId:'first',snapshotId:'same'}),'online')
assert.equal(statusMode(snapshot,{instanceId:'first',snapshotId:'new'}),'stale')
assert.equal(statusMode(snapshot,{instanceId:'first',snapshotId:'same',problem:true}),'problem')
assert.equal(statusMode(snapshot,{instanceId:'second',snapshotId:'same'}),'restarted')
assert.equal(statusMode(snapshot,{snapshotId:'same'}),'restarted')

const calls=[]
globalThis.fetch=(...args)=>{calls.push(args);return Promise.resolve({ok:true})}
await request('/save',{method:'POST'})
setWritable(false)
await request('/source')
await assert.rejects(request('/save',{method:'POST'}),/保存できません/)
await assert.rejects(request('/save',{method:'delete'}),/保存できません/)
assert.equal(calls.length,2)
setWritable(true)
await request('/save',{method:'POST'})
assert.equal(calls.length,3)
console.log('Connection write guard OK')
