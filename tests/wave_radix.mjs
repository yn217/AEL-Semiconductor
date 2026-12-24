import assert from 'node:assert/strict'
import {formatWaveValue as format} from '../viewer/features/waveform/wave-radix.mjs'
assert.equal(format('101',8),'00000101')
assert.equal(format('101',8,'hex'),'0x05')
assert.equal(format('1111',4,'signed'),'-1')
assert.equal(format('1111',4,'unsigned'),'15')
assert.equal(format('1',8,'signed'),'1')
assert.equal(format('x1',4,'hex'),'bxxx1')
assert.equal(format('z',4,'signed'),'bzzzz')
assert.equal(format(null,8,'hex'),'未観測')
assert.equal(format('111',2,'signed'),'b111')
assert.equal(format('1'+'0'.repeat(63),64,'unsigned'),'9223372036854775808')
assert.ok(format('1',4097,'unsigned').startsWith('b'))
console.log('Wave radix: PASS')
