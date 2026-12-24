import assert from 'node:assert/strict'
import {valueAt,signalEvents} from '../viewer/features/waveform/waveform-values.mjs'
import {formatWaveValue} from '../viewer/features/waveform/wave-radix.mjs'
// Core unknown results (value:null) must reach the screen as 未観測, never 0 or a carried-over value.
const show=(s,t,radix='binary')=>formatWaveValue(valueAt(s,t),s.width,radix)
const uninit={width:4,initial:null,changes:[['10','1']]}
assert.equal(show(uninit,5n),'未観測')
assert.equal(show(uninit,10n),'0001')
const gap={width:4,initial:'1',changes:[['12',null],['20',null],['23','0']]}
for(const r of ['binary','hex','signed','unsigned'])assert.equal(show(gap,21n,r),'未観測')
const cut={width:1,initial:'1',changes:[['5','0']],validBefore:'10'}
assert.equal(show(cut,9n),'0')
assert.equal(show(cut,10n),'未観測')
assert.equal(signalEvents(cut,10n,20n)[0][1],null)
const xz={width:4,initial:'x',changes:[['3','z']]}
assert.equal(show(xz,0n,'hex'),'bxxxx')
assert.equal(show(xz,3n,'unsigned'),'bzzzz')
assert.notEqual(show(xz,0n,'signed'),'0')
console.log('Waveform unknown display: PASS')
