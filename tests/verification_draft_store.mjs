import test from 'node:test'
import assert from 'node:assert/strict'
import {verificationDraftStore} from '../viewer/features/verification-plan/verification-draft-store.mjs'
test('drafts survive recreation only in matching scope and clear on removal',()=>{
  const values=new Map(),storage={getItem:k=>values.get(k),setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k)}
  const scope={projectId:'P',snapshotId:'S',profileId:'D'}
  const store=verificationDraftStore(storage,scope)
  assert.equal(store.put('trace',{type:'semantic',value:{reason:'draft'}}),true)
  assert.equal(verificationDraftStore(storage,scope).read().trace.value.reason,'draft')
  assert.deepEqual(verificationDraftStore(storage,{...scope,snapshotId:'old'}).read(),{})
  store.remove('trace');assert.deepEqual(store.read(),{})
  store.put('a',1);store.clear();assert.deepEqual(store.read(),{})
})
