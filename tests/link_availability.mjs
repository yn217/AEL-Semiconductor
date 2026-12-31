import assert from 'node:assert/strict'
import {rtlAvailability,rtlLinkSummary} from '../viewer/features/spec-rtl/link-availability.mjs'

const state=(impact,req={})=>rtlAvailability(impact,req).state
assert.equal(state({followAnchor:{id:'A'},previewAnchor:{id:'B'}}),'approved')
assert.equal(state({previewAnchor:{id:'B'}}),'candidate')
assert.equal(state({targets:[{anchor:{valid:false}}]}),'unresolved')
assert.equal(state({targets:[{anchor:{valid:true}}]}),'inactive')
assert.equal(state({targets:[],targetCount:100},{outOfProfileRtlLinkCount:1}),'inactive')
assert.equal(state({targets:[]},{outOfProfileRtlLinkCount:1}),'profile')
assert.equal(state({targets:[]}),'missing')
assert.equal(state({targets:[],rtlLinkStates:{stale:1,unresolved:1}}),'stale')
assert.equal(state({targets:[{anchor:{valid:true}}],rtlLinkStates:{unresolved:1}}),'unresolved')
assert.equal(state({targets:[{anchor:{valid:true}}],rtlLinkStates:{approved:1}}),'indirect')
assert.equal(state({targets:[{anchor:{valid:true}}],rtlLinkStates:{}}),'missing')
assert.match(rtlLinkSummary({rtlLinkStates:{approved:2,candidate:1,stale:3,unresolved:1,inactive:1}}),
  /承認 2 \/ 候補 1 \/ 変更後要確認 3 \/ 欠損 1 \/ 無効 1/)
assert.match(rtlLinkSummary({rtlLinkStates:{}}),/未登録/)
assert.match(rtlLinkSummary({}),/未判定/)
