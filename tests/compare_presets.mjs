import assert from 'node:assert/strict'
import {comparePresets,comparisonPreset} from '../viewer/compare-presets.mjs'

for(const [name,{leftRtl,leftPattern,rightKind}] of Object.entries(comparePresets)){
  if(leftRtl){
    assert.equal(comparisonPreset(leftPattern,rightKind,true,'rtl'),name)
    assert.equal(comparisonPreset(leftPattern,rightKind,true,'spec'),'')
    continue
  }
  assert.equal(comparisonPreset(leftPattern,rightKind),name)
  assert.equal(comparisonPreset(leftPattern,rightKind,true),'')
}
assert.equal(comparisonPreset(false,'log'),'')
assert.equal(comparisonPreset(true,'rtl'),'')
