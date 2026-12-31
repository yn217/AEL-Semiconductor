import assert from 'node:assert/strict'
import {matchesJudgmentReceipt} from '../viewer/services/judgment-recovery.mjs'

const submitted={snapshotId:'S',profileId:'P',traceId:'T',traceDigest:'D',instance:'top',
  aspect:'behavior',state:'MATCH',reason:' checked ',version:2,key:'request-1234567890'}
const receipt={...submitted,reason:'checked',version:3,freshness:'CURRENT'}
const result={context:{snapshotId:'S',profileId:'P',traceId:'T'},judgments:{behavior:receipt}}
assert.equal(matchesJudgmentReceipt(result,submitted),true)
for(const change of [{key:'other'},{version:4},{freshness:'STALE'},{instance:'other'},{reason:'different'}])
  assert.equal(matchesJudgmentReceipt({...result,judgments:{behavior:{...receipt,...change}}},submitted),false)
assert.equal(matchesJudgmentReceipt({...result,context:{...result.context,snapshotId:'old'}},submitted),false)
assert.equal(matchesJudgmentReceipt(null,submitted),false)
