import test from 'node:test'
import assert from 'node:assert/strict'
import {confirmedBulkTargets} from '../viewer/services/human-review.mjs'

test('bulk approval requires each displayed target and common evidence',()=>{
  const targets=['A','B']
  assert.equal(confirmedBulkTargets(targets,new Set(['A']),true),null)
  assert.equal(confirmedBulkTargets(targets,new Set(targets),false),null)
  assert.equal(confirmedBulkTargets(['A','A'],new Set(['A']),true),null)
  assert.deepEqual(confirmedBulkTargets(targets,new Set(targets),true),targets)
})
