import test from 'node:test'
import assert from 'node:assert/strict'
import {verifyScaleRow} from './combination_scale_oracle.mjs'

test('decimal oracle rejects wrong assignments and outputs', () => {
  const domains = ['a','b','c','d','e','f']
  const row = {index:120003, assignments:{a:1,b:2,c:0,d:0,e:0,f:3}, rowState:'DEFINED',
    outputs:[{target:'out',definitionState:'DEFINED',value:1}]}
  assert.deepEqual(verifyScaleRow(row,domains,120003), ['1','2','0','0','0','3','1','DEFINED','UNTESTED','PENDING'])
  assert.throws(()=>verifyScaleRow({...row, assignments:{...row.assignments,f:4}},domains,120003))
  assert.throws(()=>verifyScaleRow({...row, outputs:[{...row.outputs[0],value:0}]},domains,120003))
})
