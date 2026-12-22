import assert from 'node:assert/strict'
import {rtlAvailability} from '../viewer/features/spec-rtl/link-availability.mjs'

const state=(impact,req={})=>rtlAvailability(impact,req).state
assert.equal(state({followAnchor:{id:'A'},previewAnchor:{id:'B'}}),'approved')
assert.equal(state({previewAnchor:{id:'B'}}),'candidate')
assert.equal(state({targets:[{anchor:{valid:false}}]}),'unresolved')
assert.equal(state({targets:[{anchor:{valid:true}}]}),'inactive')
assert.equal(state({targets:[],targetCount:100},{outOfProfileRtlLinkCount:1}),'inactive')
assert.equal(state({targets:[]},{outOfProfileRtlLinkCount:1}),'profile')
assert.equal(state({targets:[]}),'missing')
