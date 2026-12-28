import assert from 'node:assert/strict'
import {buildHighlightIndex,highlightLinesInWindow} from '../viewer/rendering/span-index.js'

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

// The object index is used below the packed worker threshold. Dense disjoint
// spans on one line must not all be visited just to identify painted lines.
const anchors=Array.from({length:4000},(_,i)=>({snapshot:{span:{
  startLine:4,startColumn:2*i+1,endLine:4,endColumn:2*i+2}}}))
anchors.push({snapshot:{span:{startLine:4,startColumn:8001,endLine:7,endColumn:1}}})
const objectIndex=buildHighlightIndex('RTL',anchors)
let objectReads=0
objectIndex.items=new Proxy(objectIndex.items,{get(target,key){
  if(typeof key==='string'&&/^\d+$/.test(key))objectReads++
  return Reflect.get(target,key)
}})
assert.deepEqual([...highlightLinesInWindow(objectIndex,4,8)],[4,5,6])
assert.ok(objectReads<200,`Unexpected object span reads: ${objectReads}`)

// Compare the optimized object path with the general interval tree across
// overlapping, adjacent and multiline source ranges.
let seed=42
const random=n=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed%n}
for(let trial=0;trial<40;trial++){
  const ranges=Array.from({length:60},()=>{
    const startLine=1+random(24),startColumn=1+random(20)
    const endLine=startLine+random(4)
    return {snapshot:{span:{startLine,startColumn,endLine,
      endColumn:endLine===startLine?startColumn+1+random(5):1+random(20)}}}
  })
  const index=buildHighlightIndex('RTL',ranges)
  for(let first=1;first<=28;first++){
    const expected=new Set()
    for(const {snapshot:{span:s}} of index.items){
      const end=s.endLine-Number(s.endLine>s.startLine&&s.endColumn===1)
      for(let line=Math.max(first,s.startLine);line<=Math.min(first+3,end);line++)expected.add(line)
    }
    assert.deepEqual([...highlightLinesInWindow(index,first,first+3)],[...expected])
  }
}
