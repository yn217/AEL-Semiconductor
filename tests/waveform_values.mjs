import assert from 'node:assert/strict'
import {valueAt,signalEvents,adjacentChange} from '../viewer/features/waveform/waveform-values.mjs'
const signal={initial:null,changes:[['5','0'],['10','1'],['10','x'],['9223372036854775807','z']]}
for(const [tick,expected] of [[0n,null],[5n,'0'],[9n,'0'],[10n,'x'],[9223372036854775807n,'z']])
  assert.equal(valueAt(signal,tick),expected)
assert.equal(valueAt({initial:'1',changes:[]},0n),'1')
const gap={initial:'1',changes:[['12',null],['20',null],['23','0']]}
assert.equal(valueAt(gap,11n),'1')
assert.equal(valueAt(gap,21n),null)
assert.equal(valueAt(gap,23n),'0')
const truncated={initial:'0',changes:[['5','1'],['10','0']],validBefore:'10'}
assert.equal(valueAt(truncated,9n),'1')
assert.equal(valueAt(truncated,10n),null)
assert.deepEqual(signalEvents(truncated,0n,20n),[['0','0'],['5','1'],['10',null],['20',null]])
assert.deepEqual(signalEvents(truncated,7n,15n),[['7','1'],['10',null],['15',null]])
assert.deepEqual(signalEvents(truncated,12n,20n),[['12',null],['20',null]])
assert.deepEqual(signalEvents(signal,10n,20n),[['10','0'],['10','1'],['10','x'],['20',null]])
let reads=0
const many=new Proxy(Array.from({length:100000},(_,i)=>[String(i),String(i%2)]),{
  get(target,key,receiver){if(/^\d+$/.test(String(key)))reads++;return Reflect.get(target,key,receiver)}
})
assert.deepEqual(signalEvents({initial:null,changes:many},99995n,99997n),
  [['99995','0'],['99995','1'],['99996','0'],['99997','1'],['99997',null]])
assert.ok(reads<30,`Expected logarithmic lookup, got ${reads} reads`)
const signals=[truncated,{initial:null,changes:[['3','1'],['12','0'],['9223372036854775807','1']]}]
assert.equal(adjacentChange(signals,3n,1,0n,20n),5n)
assert.equal(adjacentChange(signals,11n,-1,0n,20n),5n)
assert.equal(adjacentChange(signals,5n,1,0n,20n),12n)
assert.equal(adjacentChange(signals,12n,1,0n,20n),null)
assert.equal(adjacentChange(signals,12n,1,0n,9223372036854775807n),9223372036854775807n)
console.log('Waveform cursor values: PASS')
