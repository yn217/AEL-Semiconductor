import assert from 'node:assert/strict'
import {highlightLinesInWindow} from '../viewer/rendering/span-index.js'

// Disjoint spans on one long line, followed by a span crossing lines.
const spans=[]
for(let i=0;i<100000;i++)spans.push(4,2*i+1,4,2*i+2)
spans.push(4,200001,7,1, 7,2,8,3, 10,1,10,4)
let reads=0
const packed=new Proxy(spans,{get(target,key){
  if(typeof key==='string'&&/^\d+$/.test(key))reads++
  return Reflect.get(target,key)
}})
for(const [first,last] of [[1,12],[5,6],[7,8],[9,12],[1,3]]){
  const expected=new Set()
  for(let i=0;i<spans.length;i+=4){
    const end=spans[i+2]-Number(spans[i+2]>spans[i]&&spans[i+3]===1)
    for(let line=Math.max(first,spans[i]);line<=Math.min(last,end);line++)expected.add(line)
  }
  reads=0
  assert.deepEqual([...highlightLinesInWindow({packed},first,last)],[...expected])
  assert.ok(reads<500,`Unexpected coordinate reads: ${reads}`)
}
