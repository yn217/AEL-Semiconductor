import test from 'node:test'
import assert from 'node:assert/strict'
import {auditEvidence, compareEvidenceRuns, assessRetestConditions, displayEvidenceValue} from '../viewer/features/verification-plan/result-evidence-audit.mjs'

test('synthetic and stale PASS are never current evidence', () => {
  const demo = auditEvidence({status:'pass', freshness:'current', provenance:'synthetic', commandCheck:'matched'})
  assert.equal(demo.current, false)
  assert.equal(demo.synthetic, true)
  assert.ok(demo.notes.some(note => note.includes('合成')))
  const stale = auditEvidence({status:'pass', freshness:'stale'})
  assert.equal(stale.current, false)
  assert.ok(stale.notes.some(note => note.includes('Checker')))
})

test('compare all recorded inputs and retain missing values as unknown', () => {
  const rows = compareEvidenceRuns(
    {manifest:{seed:0, tool:{name:'sim',version:'1'}, provenance:'imported', inputs:{rtlDigest:'old', custom:'a'}}},
    {manifest:{seed:0, tool:{name:'sim',version:'2'}, provenance:'synthetic', inputs:{rtlDigest:'new', extra:'b'}}})
  const state = key => rows.find(row => row.key === key).state
  assert.equal(state('seed'), 'same')
  assert.equal(state('inputs.rtlDigest'), 'changed')
  assert.equal(state('inputs.custom'), 'unknown')
  assert.equal(state('inputs.extra'), 'unknown')
  assert.equal(state('tool.name'), 'same')
  assert.equal(state('tool.version'), 'changed')
  assert.equal(state('provenance'), 'changed')
  assert.equal(displayEvidenceValue(0), '0')
})

test('compare recorded revisions and artifact references independent of ordering', () => {
  const rows = compareEvidenceRuns(
    {manifest:{revision:1, artifacts:['LOG-B','LOG-A']}},
    {manifest:{revision:2, artifacts:['LOG-A','LOG-B']}})
  assert.equal(rows.find(row=>row.key==='revision').state, 'changed')
  assert.equal(rows.find(row=>row.key==='artifacts').state, 'same')
  assert.equal(compareEvidenceRuns({manifest:{}}, {manifest:{artifacts:[]}})
    .find(row=>row.key==='artifacts').state, 'unknown')
})

test('retest distinguishes changed RTL from changed reproduction conditions', () => {
  const before={runId:'R1',patternId:'P',checkpointId:'C',profileId:'F',manifest:{seed:0,
    test:'fifo_test',instanceId:'top.dut',compileConfiguration:{defines:['SIM']},
    elaborationConfiguration:{width:8},timebase:'1ns',clockDomain:'clk',
    tool:{name:'sim',version:'1'},inputs:{specDigest:'s',rtlDigest:'old',testDigest:'t',
      traceDigest:'x',profileDigest:'p',commandDigest:'c'}}}
  const after=structuredClone(before)
  after.runId='R2';after.manifest.inputs.rtlDigest='new'
  assert.equal(assessRetestConditions(before,after).state,'matched')
  after.manifest.seed=1
  assert.deepEqual(assessRetestConditions(before,after).differences,['seed'])
  delete after.manifest.tool.version
  assert.deepEqual(assessRetestConditions(before,after).missing,['tool.version'])
  after.runId='R1'
  assert.ok(assessRetestConditions(before,after).differences.some(x=>x.includes('同一 Run')))
})

test('retest refuses mismatched or missing simulation configuration',()=>{
  const before={runId:'a',manifest:{compileConfiguration:{defines:['A']},timebase:'1ns'}}
  const after={runId:'b',manifest:{compileConfiguration:{defines:['B']},timebase:'10ns'}}
  const result=assessRetestConditions(before,after)
  assert.ok(result.differences.includes('compileConfiguration'))
  assert.ok(result.differences.includes('timebase'))
  assert.ok(result.missing.includes('clockDomain'))
  assert.equal(result.state,'different')
})
