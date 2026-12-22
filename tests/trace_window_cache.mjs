import assert from 'node:assert/strict'
import {createTraceSourceIndex} from '../viewer/rendering/trace-edges.mjs'

const targets=Array.from({length:300},(_,i)=>({
  anchor:{artifact:'RTL',snapshot:{span:{startLine:i+1,endLine:i+1,endColumn:2}}},
  refs:[{node:{id:'REQ-'+i},t:{id:'TR-'+i,reviewState:'approved'}}]
}))
const tasks=[]
const resolve=createTraceSourceIndex(()=>null,{
  onReady(){},onError(error){throw error},
  yieldControl:()=>new Promise(done=>tasks.push(done))
})
const window={first:1,last:300}
// Rapid selection changes cancel obsolete builds before they scan the catalog.
for(let i=0;i<12;i++)resolve.windowTargets(targets,'RTL',window,'REQ-'+i)
assert.equal(resolve.state().pending,8)
while(tasks.length){tasks.shift()();await new Promise(done=>setImmediate(done))}
assert.deepEqual(resolve.state(),{pending:0,error:false})
assert.equal([...resolve.windowTargets(targets,'RTL',window,'REQ-11')].length,1)
assert.equal([...resolve.windowTargets(targets,'RTL',window,'REQ-0')].length,0)
assert.equal(resolve.state().pending,1)
resolve.dispose()
while(tasks.length){tasks.shift()();await new Promise(done=>setImmediate(done))}
console.log('Trace window cache checks passed')
