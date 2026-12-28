import test from 'node:test'
import assert from 'node:assert/strict'
import {auditEvidence,checkpointAuditLabel} from '../viewer/features/verification-plan/result-evidence-audit.mjs'

test('recorded PASS stays separate from comparison evidence',()=>{
  const run={status:'pass',freshness:'current',commandCheck:'matched',artifactId:'LOG',
    resultAudit:{status:'UNVERIFIED',reasons:['comparison_counts_not_recorded']}}
  assert.match(checkpointAuditLabel(run.resultAudit),/未確認/)
  assert.ok(auditEvidence(run).notes.some(n=>n.includes('非空比較数')))
  assert.equal(run.status,'pass')
  assert.match(checkpointAuditLabel({status:'SUSPECT'}),/要確認/)
})
