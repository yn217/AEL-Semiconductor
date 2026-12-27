import assert from 'node:assert/strict'
import {timelineSegments} from '../viewer/features/contracts/performance-contract.mjs'
assert.deepEqual(timelineSegments([
  {requestNs:'10000000000000000000.1',responseNs:'10000000000000000000.2'},
  {requestNs:'10000000000000000000.2',responseNs:'10000000000000000000.3'},
  {requestNs:'10000000000000000000.2',responseNs:null}
]),[{left:0,width:50},{left:50,width:50},null])
assert.deepEqual(timelineSegments([{requestNs:'5',responseNs:'4'}]),[null])
assert.deepEqual(timelineSegments([{requestNs:'0',responseNs:'0'}]),[{left:0,width:0}])
