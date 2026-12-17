import assert from 'node:assert/strict'
import {unpackDisplaySpans,readDisplaySpans} from '../viewer/span-wire.mjs'
const result=unpackDisplaySpans({format:'span4',spans:[1,3,2,5,9,2,9,8]},'RTL')
assert.deepEqual(result.map(a=>a.snapshot.span),[
  {startLine:1,startColumn:3,endLine:2,endColumn:5},
  {startLine:9,startColumn:2,endLine:9,endColumn:8}])
assert.ok(result.every(a=>a.valid&&a.artifact==='RTL'))
assert.deepEqual(unpackDisplaySpans({format:'span4',spans:[]},'RTL'),[])
assert.throws(()=>unpackDisplaySpans({format:'span4',spans:[1]},'RTL'))
const buffer=new ArrayBuffer(32),view=new DataView(buffer)
;[1,3,2,5].forEach((value,i)=>view.setFloat64(i*8,value,true))
const binary=await readDisplaySpans(new Response(buffer))
assert.deepEqual(unpackDisplaySpans(binary,'RTL')[0].snapshot.span,result[0].snapshot.span)
await assert.rejects(()=>readDisplaySpans(new Response(new ArrayBuffer(3))))
console.log('Span wire: PASS')
