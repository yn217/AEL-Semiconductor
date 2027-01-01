import test from 'node:test'
import assert from 'node:assert/strict'
import {interactionExport} from '../viewer/features/operation-combination/interaction-preview.mjs'

const cases=[{id:'A',title:'=SUM(1), "q"',gaps:['missing_value','no_expectation']},{id:'B',title:'ok',gaps:[]}]
test('CSV exports independent state axes and evidence IDs',()=>{
  const rows=interactionExport([{id:'C',title:'case',gaps:['missing_value'],status:{
    specification:{state:'gap'},plan:{state:'planned',requirementIds:['R'],patternIds:['P'],candidatePatternIds:['Q']},
    execution:{state:'stale',stalePatternIds:['OLD']}}}],'csv',false,false,true).split('\r\n')
  assert.match(rows[0],/specification_state,specification_groups,plan_state,execution_state,requirement_ids/)
  assert.equal(rows[1],'C,case,missing_value,gap,,planned,stale,R,P,Q,OLD')
})
test('CSV neutralises formulas and quotes, keeps gap codes in their own column',()=>{
  const csv=interactionExport(cases,'csv',true).split('\r\n')
  assert.equal(csv[0],'case_id,title,specification_gaps')
  assert.equal(csv[1],'A,"\'=SUM(1), ""q""",missing_value no_expectation')
  assert.equal(csv[2],'B,ok,')
})
test('JSON never claims verification and records the filter',()=>{
  const data=JSON.parse(interactionExport(cases.slice(1),'json',false))
  assert.equal(data.verified,false);assert.equal(data.gapsOnly,false)
  assert.deepEqual(data.cases,[{id:'B',title:'ok',specificationGaps:[]}])
})
test('a case without gaps data is exported with an empty list, not as defined-by-default text',()=>{
  const data=JSON.parse(interactionExport([{id:'C',title:'t'}],'json',false))
  assert.deepEqual(data.cases[0].specificationGaps,[])
})
test('truncation is recorded inside both file formats',()=>{
  assert.equal(JSON.parse(interactionExport(cases,'json',false,true)).truncated,true)
  assert.equal(JSON.parse(interactionExport(cases,'json',false)).truncated,false)
  assert.match(interactionExport(cases,'csv',false,true),/\(truncated\)/)
  assert.doesNotMatch(interactionExport(cases,'csv',false),/truncated/)
})

import {expectationValueLabel} from '../viewer/features/operation-combination/interaction-preview.mjs'
test('missing and blank expectation values are not shown as if they were values',()=>{
  assert.equal(expectationValueLabel(null),'(値なし)')
  assert.equal(expectationValueLabel(undefined),'(値なし)')
  assert.equal(expectationValueLabel('  '),'(空文字)')
  assert.equal(expectationValueLabel('null'),'null')
  assert.equal(expectationValueLabel(0),'0')
})
