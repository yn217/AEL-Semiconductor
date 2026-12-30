import test from 'node:test'
import assert from 'node:assert/strict'
import {compareRunConditions,compareCheckpointResults,regressionHandoffs} from '../viewer/features/contracts/failure-analysis.mjs'

test('handoff requires an explicit run, checkpoint and matching target configuration',()=>{
  const target={testRef:'T',profileId:'p',seed:1,compileDigest:'c',runOptionsDigest:'r'}
  const attempt={...target,runId:'R',attemptId:'A',snapshotId:'s',requiredCheckpointIds:['VP/CP']}
  const data={status:'ok',snapshotId:'s',profileId:'p',batches:[{id:'B',requiredTargets:[target],attempts:[attempt]}]}
  const context={snapshotId:'s',profileId:'p',runId:'R',pattern:'VP',checkpoint:'CP'}
  assert.equal(regressionHandoffs(data,context)[0].execution,'not_requested')
  assert.deepEqual(regressionHandoffs(data,{...context,runId:'other'}),[])
  assert.deepEqual(regressionHandoffs(data,{...context,checkpoint:'other'}),[])
  assert.deepEqual(regressionHandoffs(data,{...context,snapshotId:'other'}),[])
  attempt.compileDigest='other'
  assert.deepEqual(regressionHandoffs(data,context),[])
})

test('a later recorded pass never confirms the cause or hides changed conditions',()=>{
  const before={recordId:'R1',runId:'run1',patternId:'P',checkpointId:'C',status:'fail',freshness:'stale',manifest:{inputs:{rtl:'a'},tool:'v1',seed:1,profileId:'p'}}
  const after={recordId:'R2',runId:'run2',patternId:'P',checkpointId:'C',status:'pass',freshness:'current',commandCheck:'matched',
    resultAudit:{status:'UNVERIFIED'},manifest:{inputs:{rtl:'b'},tool:'v1',seed:2,profileId:'p'}}
  const result=compareCheckpointResults(before,after)
  assert.equal(result.state,'pass_recorded')
  assert.equal(result.causeConfirmed,false)
  assert.equal(result.conditions.inputs,'different')
  assert.equal(result.conditions.seed,'different')
  assert.ok(result.reproduction.differences.includes('seed'))
  assert.ok(result.reproduction.missing.includes('inputs.testDigest'))
  assert.ok(result.reasons.length>=3)
  assert.equal(compareCheckpointResults(after,before).state,'unresolved')
  assert.equal(compareCheckpointResults(before,before).state,'unknown')
  assert.equal(compareCheckpointResults(before,{...after,checkpointId:'other'}).state,'different_target')
  assert.equal(compareCheckpointResults(before,{...after,checkpointId:null}).state,'unknown')
  assert.equal(compareCheckpointResults(before,{...after,runId:'run1'}).state,'unknown')
})

test('run comparison preserves missing and changed configuration',()=>{
  const a={manifest:{inputs:[{id:'RTL',hash:'a'}],tool:{name:'sim',version:'1'},seed:0,profileId:'p'}}
  const b={manifest:{inputs:[{hash:'b',id:'RTL'}],tool:{version:'1',name:'sim'},seed:0}}
  assert.deepEqual(compareRunConditions(a,b),{inputs:'different',tool:'same',seed:'same',profileId:'unknown'})
  assert.equal(compareRunConditions({manifest:{inputs:[]}},{manifest:{inputs:[]}}).inputs,'unknown')
})
