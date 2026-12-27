import assert from 'node:assert/strict'
import {createAiReviewSelection} from '../viewer/features/ai-review/ai-review-selection.mjs'

const calls=[]
const selection=createAiReviewSelection({projectId:'P',profileId:'F',snapshotId:'S'},
  (...args)=>calls.push(args))
selection.select('A')
const first=selection.revision()
const pending=selection.open(first,'old','A')
selection.select('B')
selection.select('A')
assert.equal(await pending,false)
assert.equal(await selection.open(first,'detached','A'),false)
const revision=selection.revision()
const older=selection.open(revision,'older','A')
const newer=selection.open(revision,'newer','A')
assert.equal(await older,false)
assert.equal(await newer,true)
assert.deepEqual(calls,[['newer','A']])
const revoked=selection.open(revision,'private','A')
selection.revoke()
assert.equal(await revoked,false)
