import test from 'node:test'
import assert from 'node:assert/strict'
import {webcrypto} from 'node:crypto'
import {createSpecEditorDetail} from '../viewer/features/spec-rtl/spec-editor-setup.mjs'

globalThis.crypto??=webcrypto
const element={id:'A1',kind:'anchor',text:'abc',affectedEntityRefs:['R1'],
  sourceMap:{resolved:true,anchorRef:'A1',byteSpan:{start:0,end:3},digest:'a'.repeat(64)}}
const payload={snapshotId:'S',profileId:'P',artifactId:'A',baseDigest:'b'.repeat(64),sourceText:'abc',elements:[element]}

test('setup uses pinned maps and rejects changed snapshots and overlapping drafts',async()=>{
  let response=payload,current='S'
  const request=async(url,options)=>{
    if(options?.method==='POST'){
      assert.equal(url,'/api/v1/spec-editor/validate')
      assert.equal(JSON.parse(options.body).profileId,'P')
      return {ok:true,status:200,json:async()=>({state:'valid',diagnostics:[]})}
    }
    assert.ok(['/api/spec-editor/S/A','/api/spec-editor/S/A?identity=1'].includes(url))
    return {ok:true,status:200,json:async()=>response}
  }
  const detail=await createSpecEditorDetail({snapshot:{snapshotId:'S',profileId:'P'},artifactId:'A',request,
    currentSnapshot:()=>current,requestReplacement:()=> 'new',edit:true})
  assert.equal(detail.newOp(element).replacement,'new')
  const op={id:'draft:1',kind:'replace_span',targetAnchorRef:'A1',expectedOldDigest:'a'.repeat(64),
    range:{start:0,end:3},replacement:'new',affectedEntityRefs:['R1']}
  const draft={artifactId:'A',baseSnapshotId:'S',baseDigest:payload.baseDigest,operations:[op]}
  assert.equal((await detail.check(draft)).ok,true)
  assert.equal((await detail.check({...draft,operations:[op,op]})).ok,false)
  current='S2'
  assert.equal((await detail.check(draft)).status,409)
})
