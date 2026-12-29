import assert from 'node:assert/strict'
import {interactionContextMatches} from '../viewer/features/operation-combination/interaction-preview.mjs'

const snapshot={projectId:'P',snapshotId:'S',profileId:'default'}
const page={...snapshot,previewDigest:'D'}
assert.equal(interactionContextMatches(page,snapshot,'D'),true)
for(const key of ['projectId','snapshotId','profileId','previewDigest'])
  assert.equal(interactionContextMatches({...page,[key]:'other'},snapshot,'D'),false,key)
assert.equal(interactionContextMatches({...page,projectId:null},snapshot),false)
console.log('Interaction evidence context: PASS')
