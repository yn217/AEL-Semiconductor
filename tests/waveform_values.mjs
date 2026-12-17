import assert from 'node:assert/strict'
import {valueAt} from '../viewer/waveform-values.mjs'
const signal={initial:null,changes:[['5','0'],['10','1'],['10','x'],['9223372036854775807','z']]}
for(const [tick,expected] of [[0n,null],[5n,'0'],[9n,'0'],[10n,'x'],[9223372036854775807n,'z']])
  assert.equal(valueAt(signal,tick),expected)
assert.equal(valueAt({initial:'1',changes:[]},0n),'1')
console.log('Waveform cursor values: PASS')
