import assert from 'node:assert/strict'
import {matchesJudgmentReceipt} from '../viewer/features/verification-plan/judgment-receipt.mjs'

const payload = {key:'request',version:3,snapshotId:'s',profileId:'p',traceDigest:'d',aspect:'oracle'}
const receipt = {...payload,version:4,freshness:'CURRENT'}
assert.equal(matchesJudgmentReceipt(receipt,payload),true)
for (const field of Object.keys(receipt)) {
  assert.equal(matchesJudgmentReceipt({...receipt,[field]:null},payload),false)
}
assert.equal(matchesJudgmentReceipt(null,payload),false)
