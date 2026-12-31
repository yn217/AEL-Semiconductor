import assert from 'node:assert/strict'
import {createRangeReader} from '../viewer/services/range-reader.mjs'
const calls=[]
globalThis.fetch=(url)=>new Promise(resolve=>calls.push({url,resolve}))
const read=createRangeReader(undefined,{maxConcurrent:2})
const file={id:'ART',hash:'hash',lines:10}
const span=n=>({startLine:n,startColumn:1,endLine:n,endColumn:2})
const tick=()=>new Promise(resolve=>setTimeout(resolve,0))
const bg1=read(file,span(1),10,{background:true})
const bg2=read(file,span(2),10,{background:true})
await tick()
assert.equal(calls.length,1)
const foreground=read(file,span(3),10)
await tick()
assert.equal(calls.length,2)
assert.match(calls[1].url,/\/3\/1\/3\/2$/)
const finish=call=>call.resolve({ok:true,json:async()=>({text:call.url})})
finish(calls[1]);await foreground
finish(calls[0]);await bg1
await tick()
assert.equal(calls.length,3)
finish(calls[2]);await bg2
