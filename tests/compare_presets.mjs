import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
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
const html=readFileSync(new URL('../viewer/index.html',import.meta.url),'utf8')
const options=[...html.match(/<select id="compare-preset">([\s\S]*?)<\/select>/)[1]
  .matchAll(/<option value="([^"]+)">/g)].map(match=>match[1])
assert.deepEqual(options.sort(),Object.keys(comparePresets).sort(),
  'Every comparison preset must be available in the workbench')
