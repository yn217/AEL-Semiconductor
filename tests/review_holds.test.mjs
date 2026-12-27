import test from 'node:test'
import assert from 'node:assert/strict'
import {createReviewHolds} from '../viewer/features/gap-review/review-holds.mjs'
const context={projectId:'P',profileId:'F',snapshotId:'S'}
function storage(){
  const values=new Map()
  return {get length(){return values.size},key:i=>[...values.keys()][i],getItem:k=>values.get(k),setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k)}
}
test('holds survive reload only in the same context and can be removed',()=>{
  const store=storage(), first=createReviewHolds(store,context)
  assert.deepEqual(first.put('TR-A','確認待ち','Trace'),{accepted:true,persisted:true})
  const restored=createReviewHolds(store,context)
  assert.deepEqual(restored.list(),[['TR-A',{reason:'確認待ち',kind:'Trace'}]])
  assert.deepEqual(createReviewHolds(store,{...context,snapshotId:'T'}).list(),[])
  restored.remove('TR-A')
  assert.deepEqual(createReviewHolds(store,context).list(),[])
})
test('invalid drafts and unavailable storage are reported; revocation clears stored drafts',()=>{
  const store=storage(), holds=createReviewHolds(store,context)
  assert.equal(holds.put('TR-A','','Trace').accepted,false)
  assert.equal(holds.put('TR-A','reason','unknown').accepted,false)
  holds.put('TR-A','reason','Trace');holds.clear()
  assert.deepEqual(createReviewHolds(store,context).list(),[])
  const unavailable=createReviewHolds({getItem(){throw Error()},setItem(){throw Error()}},context)
  assert.deepEqual(unavailable.put('TR-A','reason','Trace'),{accepted:true,persisted:false})
})

test('revocation removes drafts from other snapshots without touching unrelated storage',()=>{
  const store=storage(), a=createReviewHolds(store,context), b=createReviewHolds(store,{...context,snapshotId:'T'})
  a.put('TR-A','first','Trace');b.put('TR-B','second','Trace')
  store.setItem('unrelated','keep')
  a.revoke()
  assert.deepEqual(createReviewHolds(store,{...context,snapshotId:'T'}).list(),[])
  assert.equal(store.getItem('unrelated'),'keep')
})
