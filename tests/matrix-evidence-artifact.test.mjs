import test from 'node:test'
import assert from 'node:assert/strict'
import {checkpointState} from '../viewer/features/trace-graph/matrix-evidence.mjs'

test('current results require a registered evidence artifact', () => {
  const run={freshness:'current',provenance:'simulation',status:'pass',artifactId:'MISSING'}
  assert.equal(checkpointState([{...run,artifactValid:false}]),'未判定')
  assert.equal(checkpointState([{...run,status:'fail',artifactValid:false}]),'未判定')
  assert.equal(checkpointState([{...run,artifactValid:true}]),'PASS')
  assert.equal(checkpointState([{...run,artifactValid:true,freshness:'stale'}]),'未実施')
})
