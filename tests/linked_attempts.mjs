import test from 'node:test'
import assert from 'node:assert/strict'
import {linkedAttempts} from '../viewer/features/verification-plan/linked-attempts.mjs'
const ctx={snapshotId:'s',profileId:'p',patternId:'vp',expected:[{id:'cp'}]}
const attempt={snapshotId:'s',profileId:'p',attemptId:'A',runId:'R',executionStatus:'completed',
  provenance:'simulation',compileOk:true,exitCode:0,requiredCheckpointIds:['vp/cp'],
  checkpoints:[{id:'vp/cp',status:'pass'},{id:'other/cp',status:'fail'}]}
const data={snapshotId:'s',profileId:'p',status:'ok',batches:[{id:'B',attempts:[attempt]}]}
test('checkpoint result is independent of full attempt',()=>{
  const rows=linkedAttempts(data,ctx)
  assert.equal(rows.length,1)
  assert.equal(rows[0].checkpoint,'pass')
  assert.equal(rows[0].outcome,'fail')
})
test('reject stale scope, preserve missing and skip unrelated attempts',()=>{
  assert.throws(()=>linkedAttempts(data,{...ctx,snapshotId:'new'}))
  assert.deepEqual(linkedAttempts(data,{...ctx,patternId:'other2'}),[])
  const rows=linkedAttempts({...data,batches:[{attempts:[{...attempt,profileId:'old'},
    {...attempt,provenance:'demo'}]}]},ctx)
  assert.equal(rows.length,1)
  assert.equal(rows[0].checkpoint,'未記録')
  assert.equal(rows[0].outcome,'incomplete')
})
