import assert from 'node:assert/strict'
import {readWorkspaceDeepLink} from '../viewer/state/workspace-deep-link.mjs'

const snapshot={projectId:'P',profileId:'F',snapshotId:'S2'}
const read=hash=>readWorkspaceDeepLink(hash,snapshot)
assert.equal(read('#project=P&profile=F&rev=S2&req=REQ-1').params.get('req'),'REQ-1')
assert.equal(read('#req=REQ-1').status,'ok') // existing unversioned links
for(const hash of ['#project=other&req=REQ-1','#profile=other&req=REQ-1']){
  const result=read(hash)
  assert.equal(result.status,'scope-mismatch')
  assert.equal(result.params.has('req'),false)
}
const old=read('#project=P&profile=F&rev=S1&req=REQ-1&anchor=A1')
assert.equal(old.status,'revision-mismatch')
assert.equal(old.requestedRevision,'S1')
assert.equal(old.params.size,0)
const invalid=read('#rev=S2&req=%3Cscript%3E&right=unexpected&pin=RTL-1')
assert.equal(invalid.params.has('req'),false)
assert.equal(invalid.params.has('right'),false)
assert.equal(invalid.params.get('pin'),'RTL-1')
