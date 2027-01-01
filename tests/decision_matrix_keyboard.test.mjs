import assert from 'node:assert/strict'
import {decisionMatrixDestination,collectDecisionMatrix} from '../viewer/features/decision-table/decision-preview.mjs'

const cells=[{row:0,col:1},{row:0,col:3},{row:2,col:1},{row:2,col:3}]
assert.deepEqual(decisionMatrixDestination(cells,cells[0],'ArrowRight'),cells[1])
assert.deepEqual(decisionMatrixDestination(cells,cells[0],'ArrowDown'),cells[2])
assert.equal(decisionMatrixDestination(cells,cells[0],'ArrowLeft'),null)
assert.deepEqual(decisionMatrixDestination(cells,cells[3],'Home'),cells[2])
assert.deepEqual(decisionMatrixDestination(cells,cells[3],'Home',true),cells[0])
assert.equal(decisionMatrixDestination([],cells[0],'End'),null)

const rows=[{id:'defined',selections:{A:'a',B:'b'},cells:[{outputId:'O',specificationState:'defined'}]},
  {id:'gap',selections:{A:'a',B:'b'},cells:[{outputId:'O',specificationState:'undefined'}]}]
const matrix=await collectDecisionMatrix(async()=>({total:'2',rows,next:null}),{
  rowAxis:'A',colAxis:'B',outputId:'O',signal:new AbortController().signal})
assert.equal(matrix.cells.get('a\0b').row.id,'gap')
