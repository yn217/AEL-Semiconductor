import assert from 'node:assert/strict'
import {reconcileImportedConnections} from '../viewer/features/contracts/uvm-environment.mjs'

const view={snapshotId:'S',profileId:'P',static:{connections:[
  {id:'N1',owner:'env',fromPort:'mon.ap',toPort:'sb.imp'},
  {id:'N2',owner:'env',fromPort:'other.ap',toPort:'sb.imp'}]}}
const manifest={snapshotId:'S',profileId:'P',runId:'R',connectionsObserved:true,
  connections:[{from:'top.env.mon.ap',to:'top.env.sb.imp'}]}
assert.deepEqual(reconcileImportedConnections(manifest,view,'R').map(r=>r.state),
  ['observed_with_candidates','static_candidate'])
assert.deepEqual(reconcileImportedConnections({...manifest,connectionsObserved:false},view,'R').map(r=>r.state),
  ['unconfirmed','static_candidate'])
assert.equal(reconcileImportedConnections({...manifest,connectionsComplete:true},view,'R')[1].state,
  'not_in_complete_import')
assert.throws(()=>reconcileImportedConnections(manifest,view,'other'))
assert.throws(()=>reconcileImportedConnections({...manifest,demo:true},view,'R'))
