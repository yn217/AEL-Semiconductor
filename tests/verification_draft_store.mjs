import test from 'node:test'
import assert from 'node:assert/strict'
import {verificationDraftStore,clearVerificationDrafts,verificationDraftStatus} from '../viewer/features/verification-plan/verification-draft-store.mjs'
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
test('permission revocation clears every verification scope and preserves unrelated storage',()=>{
  const values=new Map([['other','keep']])
  const storage={get length(){return values.size},key:i=>[...values.keys()][i],getItem:k=>values.get(k),
    setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k)}
  for(const projectId of ['A','B'])
    verificationDraftStore(storage,{projectId,snapshotId:'S',profileId:'P'}).put('draft',{reason:'private'})
  clearVerificationDrafts(storage)
  assert.deepEqual([...values],[['other','keep']])
})

test('pattern proposals do not overwrite assessment drafts',()=>{
  const values=new Map(),storage={getItem:k=>values.get(k),setItem:(k,v)=>values.set(k,v)}
  const scope={projectId:'P',snapshotId:'S',profileId:'D'}
  const assessments=verificationDraftStore(storage,scope),patterns=verificationDraftStore(storage,{...scope,category:'pattern-proposals'})
  assessments.put('A',{reason:'assessment'});patterns.put('A',{kind:'VerificationPatternProposal'})
  assert.equal(assessments.read().A.reason,'assessment')
  assert.equal(patterns.read().A.kind,'VerificationPatternProposal')
})
test('quota failure keeps warning visible even when count changes',()=>{
  const store=verificationDraftStore({getItem:()=>null,setItem:()=>{throw Error('quota')}},
    {projectId:'P',snapshotId:'S',profileId:'D'})
  assert.equal(store.put('draft',{reason:'unsaved'}),false)
  assert.match(verificationDraftStatus(1,1),/セッション保存に失敗/)
  assert.match(verificationDraftStatus(0,1),/セッション保存に失敗/)
  assert.doesNotMatch(verificationDraftStatus(1,0),/失敗/)
})
