import assert from 'node:assert/strict'
import {paintAnchorsInWindow} from '../viewer/rendering/span-index.js'

const packed=new Float64Array([1,1,3,1, 3,2,3,5, 8,1,10,1, 12,1,12,4])
const rows=[...paintAnchorsInWindow({packed},'SPEC',{first:3,last:8})]
assert.deepEqual(rows.map(r=>r.snapshot.span),[
  {startLine:3,startColumn:2,endLine:3,endColumn:5},
  {startLine:8,startColumn:1,endLine:10,endColumn:1}
])
assert.equal([...paintAnchorsInWindow({packed},'SPEC',{first:1,last:12},1)].length,1)
