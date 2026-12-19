import assert from 'node:assert/strict'
import {buildDecisionCsv,buildTwoAxisMatrix,formatDecisionCsvCell,rowHasGap} from '../viewer/decision-preview.mjs'

assert.equal(formatDecisionCsvCell('plain'),'plain')
assert.equal(formatDecisionCsvCell(null),'')
assert.equal(formatDecisionCsvCell('=1+1'),"'=1+1")
assert.equal(formatDecisionCsvCell('+cmd'),"'+cmd")
assert.equal(formatDecisionCsvCell('-1'),"'-1")
assert.equal(formatDecisionCsvCell('@SUM(A1)'),"'@SUM(A1)")
assert.equal(formatDecisionCsvCell('\tfoo'),"'\tfoo")
assert.equal(formatDecisionCsvCell('\rbar'),'"\'\rbar"')
assert.equal(formatDecisionCsvCell('a,b'),'"a,b"')
assert.equal(formatDecisionCsvCell('a"b'),'"a""b"')
assert.equal(formatDecisionCsvCell('=a,b'),'"\'=a,b"')

const definedRow={
  id:'DC-1',
  selections:{rst:'1',wr:'1'},
  cells:[
    {outputId:'wr_accept',specificationState:'defined',expectationCandidates:[{kind:'literal',value:{type:'integer',value:'1'}}]},
    {outputId:'rd_accept',specificationState:'defined',expectationCandidates:[{kind:'literal',value:{type:'integer',value:'0'}}]},
  ],
}
const gapRow={
  id:'DC-2',
  selections:{rst:'1',wr:'=bad'},
  cells:[
    {outputId:'wr_accept',specificationState:'needs_review',expectationCandidates:[{kind:'expression',text:'@ref, "quoted"'}]},
    {outputId:'rd_accept',specificationState:'unknown',expectationCandidates:[]},
  ],
}
assert.equal(rowHasGap(definedRow),false)
assert.equal(rowHasGap(gapRow),true)

const csv=buildDecisionCsv(['rst','wr'],['wr_accept','rd_accept'],[definedRow,gapRow])
assert.ok(csv.startsWith('\ufeff'))
const lines=csv.slice(1).trimEnd().split('\r\n')
assert.equal(lines[0],'caseId,rst,wr,wr_accept:state,wr_accept:expectation,rd_accept:state,rd_accept:expectation,hasGap')
assert.equal(lines[1],'DC-1,1,1,defined,integer: 1,defined,integer: 0,false')
assert.equal(lines[2],'DC-2,1,\'=bad,needs_review,"\'@ref, ""quoted""",unknown,,true')

const matrix=buildTwoAxisMatrix([definedRow,gapRow],'rst','wr','wr_accept')
assert.deepEqual(matrix.rowValues,['1'])
assert.deepEqual(matrix.colValues,['1','=bad'])
assert.equal(matrix.cells.get('1\x001').count,1)
assert.equal(matrix.cells.get('1\x001').gapCount,0)
assert.equal(matrix.cells.get('1\x00=bad').gapCount,1)
assert.deepEqual(matrix.cells.get('1\x00=bad').states,{needs_review:1})

console.log('Decision preview: PASS')
