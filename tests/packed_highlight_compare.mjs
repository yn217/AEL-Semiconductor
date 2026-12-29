import assert from 'node:assert/strict'
import {samePackedHighlightLine,samePackedHighlightWindow,changedHighlightRows} from '../viewer/features/spec-rtl/source-window.mjs'
import {buildPackedHighlight,visibleHighlights} from '../viewer/rendering/span-index.js'

function reference(a,b,line,columns){
  const project=index=>visibleHighlights(index,line,columns).map(({snapshot:{span:s}})=>
    [s.startLine===line?s.startColumn:0,s.endLine===line?s.endColumn:columns+1])
  return JSON.stringify(project(a))===JSON.stringify(project(b))
}
let seed=42
function random(n){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed%n}
function make(){
  const spans=[]
  let line=1,column=1
  for(let i=0;i<100;i++){
    column+=1+random(4)
    if(column>40){line++;column=1}
    const end=column+1+random(3)
    spans.push(line,column,line,end);column=end
  }
  return buildPackedHighlight('A',Float64Array.from(spans))
}
for(let i=0;i<30;i++){
  const a=make(),b=i%3===0?a:make()
  for(let line=1;line<=30;line++)for(const columns of [0,1,8,40,4096])
    assert.equal(samePackedHighlightLine(a,b,line,columns),reference(a,b,line,columns))
}
// Dense packed rows must not expand through the object-producing callback.
const coords=[]
for(let i=1;i<4000;i+=2)coords.push(2,i,2,i+1)
const a=buildPackedHighlight('A',Float64Array.from(coords))
const b=buildPackedHighlight('A',Float64Array.from(coords))
assert.equal(changedHighlightRows(a,b,2,['x'.repeat(4096)],null,()=>{throw Error('expanded')}).size,0)
assert.equal(samePackedHighlightWindow(a,b,1,4),true)
const packed=values=>buildPackedHighlight('A',Float64Array.from(values))
const left=packed([1,1,1,3, 5,2,5,4, 9,1,9,2])
const right=packed([1,1,1,2, 5,2,5,4, 9,1,9,3])
assert.equal(samePackedHighlightWindow(left,right,4,6),true)
assert.equal(samePackedHighlightWindow(left,right,1,5),false)
assert.equal(samePackedHighlightWindow(left,right,6,9),false)
assert.equal(samePackedHighlightWindow(left,right,2,4),true)
assert.equal(samePackedHighlightWindow(left,packed([4,1,7,1]),5,6),false)
assert.equal(samePackedHighlightWindow(null,null,1,2),false)
console.log('Packed highlight comparison: PASS')
