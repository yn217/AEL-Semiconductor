import test from 'node:test'
import assert from 'node:assert/strict'
import {dftTables,selectDftRow,findingTarget,findingEvidence} from '../viewer/features/contracts/dft-contract.mjs'

const A=n=>({anchorRef:'ANC-'+n,span:{startLine:1,endLine:2}})
const view={profile:'p1',snapshot:'s1',
  modes:{rows:[{id:'M-FUNC',kind:'functional',entryConditions:'test_en==0',clockRefs:['clk'],...A('F')},{id:'M-TEST',kind:'test',...A('T')}],findings:[]},
  chains:{rows:[{id:'C1',modeRef:'M-TEST',clockDomainRef:'tclk',elementCount:2,phases:['shift','capture'],...A('C1')}],findings:[]},
  memories:{rows:[{id:'MEM-A',status:'assigned',testRefs:['T-A'],...A('A')},{id:'MEM-B',status:'unassigned',testRefs:[],...A('B')}],findings:[{code:'MEMORY_UNASSIGNED',id:'MEM-B'}]},
  report:{rows:[{id:'T-A',memoryRef:'MEM-A',result:'fail'}],findings:[]}}

test('tables render Core results and keep unknown/unassigned visible',()=>{
  const t=dftTables(view)
  assert.equal(t.modes.rows.length,2)
  assert.deepEqual(t.memories.rows.map(r=>r.cells[1]),['assigned','unassigned'])
  assert.equal(t.report.rows[0].cells[2],'fail')
  assert.equal(t.modes.rows[1].cells[2],'unknown')
  assert.deepEqual(t.chains.rows[0].cells[4],'shift, capture')
  assert.ok(t.findings.some(f=>f.code==='MEMORY_UNASSIGNED'))
})

test('report keeps applicability and execution separate from the result',()=>{
  const t=dftTables({...view,report:{rows:[{id:'T-A',result:'outOfScope',applicability:'not_applicable',execution:'notRecorded'}],findings:[]}})
  const row=t.report.rows[0]
  assert.equal(row.cells[t.report.columns.indexOf('applicability')],'not_applicable')
  assert.equal(row.cells[t.report.columns.indexOf('execution')],'notRecorded')
})
test('missing cell shows unknown, not blank',()=>{
  const e={rows:[],findings:[]}
  const t=dftTables({modes:{rows:[{id:'M'}],findings:[]},chains:e,memories:e,report:e})
  assert.ok(t.modes.rows[0].cells.slice(1).every(c=>c==='unknown'))
})
test('undetermined marker object shows unknown, never [object Object]',()=>{
  const e={rows:[],findings:[]}
  const t=dftTables({modes:{rows:[{id:'M',entryConditions:{status:'unknown'}}],findings:[]},chains:e,memories:e,report:e})
  assert.equal(t.modes.rows[0].cells[t.modes.columns.indexOf('entryConditions')],'unknown')
})

test('mode lists retain empty and unknown elements',()=>{
  const e={rows:[],findings:[]}
  const t=dftTables({modes:{rows:[{id:'M',clockRefs:['CLK',{status:'unknown'}],allowedFunctionalOperations:[]}],findings:[]},chains:e,memories:e,report:e})
  const row=t.modes.rows[0]
  assert.equal(row.cells[t.modes.columns.indexOf('clockRefs')],'CLK, unknown')
  assert.equal(row.cells[t.modes.columns.indexOf('allowedFunctionalOperations')],'[]')
})
test('row selection returns id and source anchor; unknown id returns null',()=>{
  const t=dftTables(view)
  assert.deepEqual(selectDftRow(t,'memories','MEM-B'),{id:'MEM-B',anchorRef:'ANC-B',span:{startLine:1,endLine:2}})
  assert.equal(selectDftRow(t,'memories','NOPE'),null)
  assert.equal(selectDftRow(t,'nosuch','X'),null)
  assert.throws(()=>dftTables(null))
})
test('finding links to the row it concerns; unknown target gives no link',()=>{
  const t=dftTables(view)
  assert.deepEqual(findingTarget(view.memories.findings[0],t),{section:'memories',id:'MEM-B'})
  assert.deepEqual(findingTarget({code:'REPORT_STALE',testRef:'T-A'},t),{section:'report',id:'T-A'})
  assert.equal(findingTarget({code:'REPORT_TEST_UNPLANNED',testRef:'T-Z'},t),null)
  assert.equal(findingTarget({code:'MODE_EXCLUSIVITY_UNKNOWN'},t),null)
})
test('finding shows the source anchor of the row it concerns; without anchor it says so',()=>{
  const t=dftTables(view)
  assert.equal(findingEvidence(view.memories.findings[0],t),'原文: ANC-B')
  assert.equal(findingEvidence({code:'MEMORY_UNASSIGNED',id:'MEM-X'},t),'原文anchor未設定')
  assert.equal(findingEvidence({code:'MODE_EXCLUSIVITY_UNKNOWN'},t),'原文anchor未設定')
  assert.equal(findingEvidence({code:'X',anchorRef:'ANC-F',id:'MEM-X'},t),'原文: ANC-F')
})
