import assert from 'node:assert/strict'
import {diagramElementPage} from '../viewer/features/waveform/registered-diagram.mjs'
import {annotationBlockReason,canAnnotateJudgment} from '../viewer/features/ai-review/ai-judgment-evidence.mjs'
import '../viewer/features/workflow/comparison-focus.mjs'

const ids=['U_FIFO','U_NOC','U_ARB']
assert.deepEqual(diagramElementPage(ids,'u_',0,2),{items:ids.slice(0,2),total:3,offset:0,previous:null,next:2})
assert.deepEqual(diagramElementPage(ids,'noc').items,['U_NOC'])
assert.deepEqual(diagramElementPage(ids,'',2,2).items,['U_ARB'])
const answer={snapshotId:'S',profileId:'P',requirementId:'R',targetId:'T',inputDigest:'D'}
assert.equal(canAnnotateJudgment(answer),true)
assert.match(annotationBlockReason({...answer,freshness:{state:'stale'}}),/旧版/)
assert.equal(canAnnotateJudgment({...answer,inputDigest:''}),false)
