import test from 'node:test'
import assert from 'node:assert/strict'
import {createReviewSessionDrafts, clearReviewSessionDrafts} from '../viewer/features/spec-rtl/review-session-drafts.mjs'

test('session drafts require matching snapshot, digest and version', () => {
  const entries = new Map()
  const storage = {get length(){return entries.size}, key(i){return [...entries.keys()][i]},
    getItem(k){return entries.get(k)}, setItem(k,v){entries.set(k,v)}, removeItem(k){entries.delete(k)}}
  const scope = {snapshotId:'s1',profileId:'p'}
  const ob = {id:'a',targetDigest:'digest',version:3}
  const drafts = createReviewSessionDrafts(storage,scope)
  assert.equal(drafts.save(ob,{action:'hold',reason:'review',correctionOf:3}),true)
  const restored = createReviewSessionDrafts(storage,scope)
  assert.equal(restored.read(ob).reason,'review')
  assert.equal(restored.read({...ob,version:4}),null)
  assert.equal(restored.read({...ob,targetDigest:'changed'}),null)
  assert.equal(createReviewSessionDrafts(storage,{...scope,snapshotId:'s2'}).read(ob),null)
  clearReviewSessionDrafts(storage)
  assert.equal(createReviewSessionDrafts(storage,scope).read(ob),null)
  const projectA={...scope,projectId:'project-a'},projectB={...scope,projectId:'project-b'}
  const scoped=createReviewSessionDrafts(storage,projectA)
  assert.equal(scoped.save(ob,{action:'hold',reason:'private'}),true)
  assert.equal(createReviewSessionDrafts(storage,projectB).read(ob),null)
  assert.equal(createReviewSessionDrafts(storage,scope).read(ob),null)
  clearReviewSessionDrafts(storage)
  assert.equal(scoped.read(ob),null)
})
