import assert from 'node:assert/strict'
import {readReviewConflictSnapshot,reviewQueueExport} from '../viewer/features/gap-review/review.js'

const latest={snapshotId:'new',records:[]}
assert.deepEqual(await readReviewConflictSnapshot(async()=>({ok:true,json:async()=>latest})),latest)
await assert.rejects(()=>readReviewConflictSnapshot(async()=>({ok:false})))
await assert.rejects(()=>readReviewConflictSnapshot(async()=>({ok:true,json:async()=>({snapshotId:'new'})})))
const records=[{id:'TR-1',rationale:'確認済み'}]
assert.deepEqual(JSON.parse(reviewQueueExport('old','profile',records)),
  {expectedSnapshotId:'old',profileId:'profile',records})
