import assert from 'node:assert/strict'
import {structuredPreview, findStructuredBlock, structuredChanges} from '../viewer/features/spec-rtl/structured-edit-preview.mjs'

const block=structuredPreview('REQ',{id:{kind:'value',value:'REQ-1'},condition:{kind:'undefined'},
  effect:{kind:'value',value:'accept = 0'},exception:{kind:'dont_care'}})
const text='原文\n\n'+block+'\n\n後続'
const parsed=findStructuredBlock(text)
assert.equal(text.slice(parsed.start,parsed.end),block)
assert.equal(parsed.values.effect.value,'accept = 0')
assert.equal(parsed.values.exception.kind,'dont_care')
assert.equal(structuredPreview(parsed.kind,parsed.values),block)
assert.equal(findStructuredBlock('### REQ\n- 条件 · 値 · x'),null)
assert.equal(findStructuredBlock(block.replace('- 効果','- 未知')),null)
const acceptance=structuredPreview('ACCEPT',{expected:{kind:'not_applicable'}})
assert.equal(findStructuredBlock(acceptance).values.expected.kind,'not_applicable')
assert.deepEqual(structuredChanges('REQ',{condition:{kind:'undefined'}},'REQ',{condition:{kind:'dont_care'}}),
  [{field:'condition',before:{kind:'undefined'},after:{kind:'dont_care'}}])
assert.throws(()=>structuredPreview('REQ',{effect:{kind:'value',value:'a\nb'}}))
