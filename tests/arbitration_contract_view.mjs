import assert from 'node:assert/strict'
import {formatEligibility, formatPointerUpdate, parseTimelineEvents, timelineRows} from '../viewer/features/contracts/arbitration-contract.mjs'

assert.equal(formatPointerUpdate(null), '未判定')
assert.equal(formatPointerUpdate({pointerUpdate:null}), '未判定')
assert.equal(formatPointerUpdate({pointerUpdate:{formula:'f',event:'e',anchor:'A'}}), 'f @e (A)')
const rows = timelineRows({status:'stale', events:[
  {cycle:1, kind:'complete', requester:0, pointerPre:0, pointerPost:1},
  {cycle:2, kind:'reset', pointerPre:1, pointerPost:1}]})
assert.deepEqual(rows.map(r => [r.pointer, r.requester, r.stale]), [['0 -> 1', 0, true], ['1', '-', true]])
assert.equal(formatPointerUpdate({pointerUpdate:{formula:'unknown',event:'transaction-complete',anchor:'REQ-AWA-006',text:'TBD'}}), '未判定')
assert.equal(formatPointerUpdate({pointerUpdate:{formula:'f',event:'unknown',anchor:'A',text:'x'}}), '未判定')
assert.equal(formatEligibility({eligibility:{rule:'unknown',anchor:'REQ-AWA-001',text:'TBD'}}), '未判定 (REQ-AWA-001: TBD)')
assert.equal(formatEligibility({eligibility:{rule:'request and state==IDLE',anchor:'REQ-AWA-001',text:'IDLE時のみ'}}), 'request and state==IDLE (REQ-AWA-001: IDLE時のみ)')
const unknownRows = timelineRows({status:'current', events:[
  {cycle:5, kind:'complete', requester:1, pointerPre:0, pointerPost:'unknown'},
  {cycle:6, kind:'reset', pointerPre:'unknown', pointerPost:0}]})
assert.deepEqual(unknownRows.map(r => [r.pointer, r.stale]), [['未判定', false], ['未判定', false]])
const ownership = timelineRows({status:'current', events:[
  {cycle:1, kind:'grant_present', requester:0, presented:0, owner:null},
  {cycle:2, kind:'accept', requester:0, presented:null, owner:0},
  {cycle:3, kind:'complete', requester:0, presented:null, owner:null},
  {cycle:4, kind:'reset'}]})
assert.deepEqual(ownership.map(r => [r.presented, r.owner]), [['0','-'], ['-','0'], ['-','-'], ['未判定','未判定']])
assert.equal(parseTimelineEvents(''), null)
assert.equal(parseTimelineEvents(' [] ').length, 0)
assert.throws(() => parseTimelineEvents('{"a":1}'), /JSON配列/)
assert.throws(() => parseTimelineEvents('[1,'), /JSON/)
console.log('arbitration_contract_view ok')
