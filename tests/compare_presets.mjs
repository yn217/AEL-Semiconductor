import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {comparePresets,comparisonPreset,initialComparisonCheckpoint} from '../viewer/features/spec-rtl/compare-presets.mjs'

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
const pattern={id:'VP-1',expected:[{id:'CP-1'},{id:'CP-2'}]}
assert.deepEqual(initialComparisonCheckpoint(pattern,null,null),{pattern:'VP-1',checkpoint:'CP-1'})
assert.deepEqual(initialComparisonCheckpoint(pattern,'VP-1',null),{pattern:'VP-1',checkpoint:'CP-1'})
assert.equal(initialComparisonCheckpoint(pattern,'VP-1','CP-2'),null)
assert.equal(initialComparisonCheckpoint(pattern,'VP-2',null),null)
assert.equal(initialComparisonCheckpoint({id:'VP-1',expected:[]},null,null),null)
assert.equal(initialComparisonCheckpoint(null,null,null),null)
const html=readFileSync(new URL('../viewer/app/index.html',import.meta.url),'utf8')
const options=[...html.match(/<select id="compare-preset">([\s\S]*?)<\/select>/)[1]
  .matchAll(/<option value="([^"]+)">/g)].map(match=>match[1])
assert.deepEqual(options.sort(),Object.keys(comparePresets).sort(),
  'Every comparison preset must be available in the workbench')
