import test from 'node:test'
import assert from 'node:assert/strict'
import {waiverStatus,evaluateWaivers,renderWaivers,acceptWaiverResponse,reviewRequest} from '../viewer/features/verification-plan/verification-waiver.mjs'

const D='a'.repeat(64)
const waiver=(extra={})=>({id:'W1',lifecycle:'approved',targetId:'OB1',targetDigest:D,profileId:'P',
  reason:'not used',reviewer:'alice',expiresAt:'2026-12-31T00:00:00Z',
  extensions:{risk:{category:'not_applicable',impact:'none',recheckConditions:'on change'}},...extra})
const ctx=(extra={})=>({profileId:'P',now:'2026-12-22T00:00:00Z',digests:{OB1:D},...extra})
const items=[{id:'OB1'},{id:'OB2'}]

test('approved NA removes only its target from the denominator',()=>{
  const r=evaluateWaivers([waiver()],items,ctx({evaluations:{W1:'effective'}}))
  assert.deepEqual([r.before,r.after,r.restoredIds],[2,1,[]])
})
test('WVR-D01 expiry instant is invalid and the shortfall is restored',()=>{
  const r=evaluateWaivers([waiver()],items,ctx({now:'2026-12-31T00:00:00Z'}))
  assert.equal(r.rows[0].status,'expired');assert.equal(r.after,2);assert.deepEqual(r.restoredIds,['OB1'])
})
test('WVR-D02 other profile is rejected',()=>{
  assert.equal(waiverStatus(waiver(),ctx({profileId:'Q'})),'profile_mismatch')
})
test('WVR-D03 digest change is stale and restored',()=>{
  const r=evaluateWaivers([waiver()],items,ctx({digests:{OB1:'b'.repeat(64)}}))
  assert.equal(r.rows[0].status,'stale');assert.equal(r.after,2)
})
test('WVR-D04 known defect stays failed; risk accepted is separate',()=>{
  const w=waiver({extensions:{risk:{category:'known_defect'}}})
  const r=evaluateWaivers([w],items,ctx({evaluations:{W1:'effective'}}))
  assert.equal(r.after,2);assert.equal(r.rows[0].riskAccepted,true)
})
test('WVR-D05 tool limitation and missing category never exclude',()=>{
  for(const risk of [{category:'tool_limitation'},{}]){
    assert.equal(evaluateWaivers([waiver({extensions:{risk}})],items,ctx()).after,2)
  }
})
test('WVR-D06 unapproved waiver stays in the denominator',()=>{
  assert.equal(evaluateWaivers([waiver({lifecycle:'reviewed'})],items,ctx()).after,2)
})
test('unknown clock, expiry or digest is unknown, not effective',()=>{
  assert.equal(waiverStatus(waiver(),ctx()),'unknown')
  assert.equal(evaluateWaivers([waiver()],items,ctx()).after,2)
  assert.equal(waiverStatus(waiver(),ctx({now:'bad'})),'unknown')
  assert.equal(waiverStatus(waiver({expiresAt:'2026-12-31'}),ctx()),'unknown')
  assert.equal(waiverStatus(waiver(),ctx({digests:{}})),'unknown')
})
test('render shows fields, flags missing ones and delegates review actions',()=>{
  const made=[]
  const doc={createElement:tag=>{
    const el={tag,children:[],dataset:{},textContent:'',append(...c){this.children.push(...c)},
      replaceChildren(...c){this.children=c},setAttribute(){}};made.push(el);return el}}
  const host=doc.createElement('div');host.ownerDocument=doc
  const calls=[]
  const r=evaluateWaivers([waiver({reviewer:undefined})],items,ctx({evaluations:{W1:'effective'}}))
  renderWaivers(host,r,{onReview:(id,a)=>calls.push([id,a])})
  const texts=made.map(e=>e.textContent)
  assert.ok(texts.includes('除外前 2 件 / 除外後 1 件'))
  assert.ok(texts.includes('未記載'))
  made.find(e=>e.dataset.waiverAction==='approve').onclick()
  assert.deepEqual(calls,[['W1','approve']])
})
test('response of another snapshot/profile or malformed is discarded',()=>{
  const ok={snapshotId:'S',profileId:'P',waivers:[],shortfalls:[]}
  assert.equal(acceptWaiverResponse(ok,'S','P').ok,true)
  assert.equal(acceptWaiverResponse(ok,'T','P').reason,'snapshot_mismatch')
  assert.equal(acceptWaiverResponse(ok,'S','Q').reason,'profile_mismatch')
  assert.equal(acceptWaiverResponse({...ok,waivers:null},'S','P').reason,'invalid')
  assert.equal(acceptWaiverResponse(null,'S','P').ok,false)
})
test('approve/reject build an existing-Review POST pinned to snapshot, profile and digest',()=>{
  const data={snapshotId:'S',profileId:'P',reviews:{W1:{targetDigest:'dg'}}}
  const req=reviewRequest(data,'W1','approve',{session:'sess',reason:' ok '})
  assert.equal(req.url,'/api/v1/reviews');assert.equal(req.init.method,'POST')
  assert.deepEqual(JSON.parse(req.init.body),{expectedSnapshotId:'S',profileId:'P',targetId:'W1',targetDigest:'dg',decision:'approved',reason:'ok'})
  assert.equal(req.init.headers['X-SAEL-Session'],'sess')
  assert.equal(JSON.parse(reviewRequest(data,'W1','reject',{reason:'x'}).init.body).decision,'rejected')
})
test('no request without reason, unknown waiver, or for propose',()=>{
  const data={snapshotId:'S',profileId:'P',reviews:{W1:{targetDigest:'dg'}}}
  assert.equal(reviewRequest(data,'W1','approve',{reason:'  '}),null)
  assert.equal(reviewRequest(data,'W9','approve',{reason:'x'}),null)
  assert.equal(reviewRequest(data,'W1','propose',{reason:'x'}),null)
})
