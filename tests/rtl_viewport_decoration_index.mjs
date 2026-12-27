import assert from 'node:assert/strict'
import {indexDecorations,lineSegments} from '../viewer/features/spec-rtl/rtl-viewer.mjs'

const ranges=[
  {id:'a',layer:'primary',span:{startLine:1,startColumn:2,endLine:4,endColumn:1}},
  {id:'b',layer:'secondary',span:{startLine:3,startColumn:1,endLine:5,endColumn:3}},
  {id:'c',layer:'search',span:{startLine:4,startColumn:2,endLine:4,endColumn:4}},
  {id:'outside',layer:'search',span:{startLine:9,startColumn:1,endLine:12,endColumn:2}},
  {id:'bad',layer:'unknown',span:{startLine:3,startColumn:1,endLine:4,endColumn:2}}
]
const index=indexDecorations(ranges,3,5)
assert.deepEqual([...index.keys()].sort(),[3,4,5])
assert.deepEqual(index.get(4).map(r=>r.id),['b','c'])
for(let line=3;line<=5;line++)
  assert.deepEqual(lineSegments('abcd',line,index.get(line)||[]),lineSegments('abcd',line,ranges))
assert.equal(indexDecorations(ranges,5,3).size,0)
console.log('Viewport decoration index: PASS')
