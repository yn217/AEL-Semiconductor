import assert from 'node:assert/strict'
import {request,setWritable} from '../viewer/connection.mjs'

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
