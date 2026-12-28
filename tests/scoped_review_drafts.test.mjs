import test from 'node:test'
import assert from 'node:assert/strict'
import {createScopedReviewDraftStore} from '../viewer/services/review-draft-history.mjs'

test('review drafts survive tab reload and remain scoped to project and target version',()=>{
  const data=new Map(),storage={getItem:k=>data.get(k),setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k)}
  const draft={decision:'DEFER',reason:'check reset',due:'2026-12-20',owner:'reviewer'}
  const store=createScopedReviewDraftStore(storage,'P',2)
  assert.ok(store.set('snapshot/profile/target/v1',draft))
  store.flush()
  const restored=createScopedReviewDraftStore(storage,'P',2)
  assert.deepEqual(restored.get('snapshot/profile/target/v1'),draft)
  assert.equal(restored.get('snapshot/profile/target/v2'),undefined)
  assert.equal(createScopedReviewDraftStore(storage,'Q').get('snapshot/profile/target/v1'),undefined)
  assert.ok(restored.set('other',draft))
  assert.equal(restored.set('third',draft),false)
  restored.clear()
  assert.equal(createScopedReviewDraftStore(storage,'P').get('other'),undefined)
})
