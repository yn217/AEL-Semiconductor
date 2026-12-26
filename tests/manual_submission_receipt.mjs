import assert from 'node:assert/strict'
import {submissionRecovery,submissionFingerprint,checkSubmission} from '../viewer/features/gap-review/session-draft.mjs'

const values=new Map(), storage={getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k)}
const identity={snapshotId:'old',profileId:'p',artifactId:'A',contentHash:'hash',range:'1:1-1:2'}
const pending=submissionRecovery(storage,identity)
const fingerprint=await submissionFingerprint({id:'REQ-A',statement:'private'})
assert.equal(fingerprint.length,64)
assert.equal(pending.write({requestId:'request-1234567890',fingerprint,target:'REQ-A'}),true)
assert.equal(JSON.stringify([...values]).includes('private'),false)
assert.equal(submissionRecovery(storage,{...identity,snapshotId:'new'}).read(),null)
const snapshot={snapshotId:'old',instanceId:'server',session:'token'}
const response=data=>({ok:true,json:async()=>data})
async function check(state,current='new',baseSnapshotId='old'){
  return checkSubmission(async url=>url==='/api/status'?response({snapshotId:current,instanceId:'server'}):
    response({snapshotId:current,data:{state,baseSnapshotId}}),snapshot,'REQ-A','request-1234567890')
}
assert.equal(await check('committed'),'committed')
assert.equal(await check('committed','new','other'),'conflict')
assert.equal(await check('not-found','old'),'not-found')
assert.equal(await check('not-found'),'stale')
assert.equal(await check('conflict'),'conflict')
pending.clear();assert.equal(pending.read(),null)
console.log('Manual submission receipt OK')
