import assert from 'node:assert/strict'
import {buildHighlightIndex,buildPackedHighlight,nextHighlightOnLine,nextHighlightColumn} from '../viewer/rendering/span-index.js'

const spans=[{startLine:2,startColumn:2,endLine:2,endColumn:5},
  {startLine:2,startColumn:5000,endLine:2,endColumn:5008},
  {startLine:2,startColumn:9000,endLine:3,endColumn:2},
  {startLine:4,startColumn:1,endLine:4,endColumn:4}]
const object=buildHighlightIndex('RTL',spans.map(span=>({snapshot:{span}})))
const packed=buildPackedHighlight('RTL',Float64Array.from(spans.flatMap(s=>
  [s.startLine,s.startColumn,s.endLine,s.endColumn])))
for(const index of [object,packed]){
  assert.deepEqual(nextHighlightOnLine(index,2,4096),spans[1])
  assert.deepEqual(nextHighlightOnLine(index,2,5000),spans[2])
  assert.equal(nextHighlightOnLine(index,3,1),null)
  assert.equal(nextHighlightOnLine(index,2,9000),null)
  assert.equal(nextHighlightColumn(index,2,4096),5000)
  assert.equal(nextHighlightColumn(index,2,5002),5003)
  assert.equal(nextHighlightColumn(index,2,5008),9000)
}
console.log('Long-line highlight navigation: PASS')
