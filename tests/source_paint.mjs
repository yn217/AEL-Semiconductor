import assert from 'node:assert/strict'
import {sourcePaintSpans,sourceWindowSpans,singlePaintRange,hasVisibleSourcePaint} from '../viewer/rendering/source-paint.mjs'
import {sourceColumns} from '../viewer/features/spec-rtl/source-window.mjs'
import {buildHighlightIndex,buildPackedHighlight,visibleHighlights} from '../viewer/rendering/span-index.js'

const spans=[{startLine:2,startColumn:2,endLine:2,endColumn:4},
  {startLine:4,startColumn:3,endLine:6,endColumn:2},
  {startLine:9,startColumn:40,endLine:9,endColumn:42}]
const anchors=spans.map(span=>({snapshot:{span}}))
const indexes=[buildHighlightIndex('RTL',anchors),buildPackedHighlight('RTL',
  Float64Array.from(spans.flatMap(s=>[s.startLine,s.startColumn,s.endLine,s.endColumn])))]
for(const index of indexes)for(const text of ['abc','😀日本語😀','x'.repeat(5000)])for(let line=1;line<=10;line++){
  const expected=visibleHighlights(index,line,Math.min(sourceColumns(text).length,4096)).map(a=>a.snapshot.span)
  assert.deepEqual(sourcePaintSpans(index,line,text).spans,expected)
}
assert.equal(sourcePaintSpans(indexes[0],1,'😀').columns,null)
// Repeated paints reuse decoded packed spans, but Unicode column counts remain exact.
const packed=indexes[1]
assert.equal(sourcePaintSpans(packed,2,'abcde').spans,sourcePaintSpans(packed,2,'xyzab').spans)
// Dense rows reuse decoded spans too, while the total span budget evicts old rows.
{
  const coords=[]
  for(let line=1;line<=100;line++)for(let i=0;i<200;i++)coords.push(line,i*2+1,line,i*2+2)
  const index={artifact:'RTL',packed:Float64Array.from(coords)}, text='x'.repeat(500)
  const first=sourcePaintSpans(index,1,text).spans
  assert.equal(first.length,200)
  assert.equal(sourcePaintSpans(index,1,text).spans,first)
  for(let line=2;line<=100;line++)assert.equal(sourcePaintSpans(index,line,text).spans.length,200)
  assert.notEqual(sourcePaintSpans(index,1,text).spans,first,'dense rows remain within the span budget')
}
assert.deepEqual(sourcePaintSpans(packed,2,'😀😀').spans,
  visibleHighlights(packed,2,2).map(a=>a.snapshot.span))
// A long UTF-16 row can contain fewer source columns than its code-unit length.
// Do not paint an anchor past the actual Unicode source position.
for(const index of indexes){
  assert.equal(sourcePaintSpans(index,9,'😀'.repeat(20)).spans.length,0)
  assert.equal(sourcePaintSpans(index,9,'x'.repeat(40)).spans.length,1)
}
const bounds={left:0,top:0,right:100,bottom:100,width:100,height:100}
const mark=rect=>({getClientRects:()=>[rect]})
const pane=marks=>({getBoundingClientRect:()=>bounds,querySelectorAll:selector=>{
  assert.equal(selector,'mark[data-trace-paint]');return marks
}})
assert.equal(hasVisibleSourcePaint(pane([mark({...bounds,top:101,bottom:110})])),false)
assert.equal(hasVisibleSourcePaint(pane([mark(bounds)])),true)
// Check every overlap shape against the character-level general renderer.
const span=(start,end)=>({startLine:2,startColumn:start,endLine:2,endColumn:end})
for(let a=1;a<9;a++)for(let b=a+1;b<=10;b++)for(let c=1;c<9;c++)for(let d=c+1;d<=10;d++){
  const r=singlePaintRange(span(a,b),2,9,span(c,d))
  const partial=c<b&&d>a&&!(c<=a&&d>=b)
  assert.equal(r===null,partial)
  if(r)for(let column=1;column<=9;column++){
    const painted=column-1>=r.start&&column-1<r.end
    assert.equal(painted,column>=a&&column<b)
    if(painted)assert.equal(r.primary,column>=c&&column<d)
  }
}
console.log('Source paint equivalence: PASS')

if(process.argv.includes('--benchmark')){
  const text='日本語😀'.repeat(800), index=indexes[0], rows=64, iterations=100
  function measure(fn){const start=performance.now();let count=0
    for(let j=0;j<iterations;j++)for(let line=1;line<=rows;line++)count+=fn(index,line,text).length
    return {ms:Math.round(performance.now()-start),count}}
  const before=measure((idx,line,row)=>visibleHighlights(idx,line,Math.min(sourceColumns(row).length,4096)))
  const after=measure((idx,line,row)=>sourcePaintSpans(idx,line,row).spans)
  assert.equal(before.count,after.count)
  console.log(JSON.stringify({rows,iterations,before,after}))
}
const windowSpans=[...sourceWindowSpans(spans.map(span=>({valid:true,snapshot:{span}})),3,4)]
assert.deepEqual(windowSpans,[[],[spans[1]],[spans[1]],[spans[1]]])
assert.deepEqual([...sourceWindowSpans([{valid:true,snapshot:{span:{startLine:1.5,endLine:3}}}],1,3)],
  [[],[],[]])
