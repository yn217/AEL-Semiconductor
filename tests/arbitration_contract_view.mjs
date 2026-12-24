import assert from 'node:assert/strict'
import {formatPointerUpdate, timelineRows} from '../viewer/features/contracts/arbitration-contract.mjs'

assert.equal(formatPointerUpdate(null), '未判定')
assert.equal(formatPointerUpdate({pointerUpdate:null}), '未判定')
assert.equal(formatPointerUpdate({pointerUpdate:{formula:'f',event:'e',anchor:'A'}}), 'f @e (A)')
const rows = timelineRows({status:'stale', events:[
  {cycle:1, kind:'complete', requester:0, pointerPre:0, pointerPost:1},
  {cycle:2, kind:'reset', pointerPre:1, pointerPost:1}]})
assert.deepEqual(rows.map(r => [r.pointer, r.requester, r.stale]), [['0 -> 1', 0, true], ['1', '-', true]])
console.log('arbitration_contract_view ok')
