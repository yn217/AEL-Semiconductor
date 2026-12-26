import assert from 'node:assert/strict'
import {formatNumeric} from '../viewer/features/contracts/datapath-numeric.mjs'

assert.equal(formatNumeric('18446744073709551615',64,'hex'),'0xffffffffffffffff')
assert.equal(formatNumeric('18446744073709551615',64,'real',3),'-0.125')
assert.equal(formatNumeric('9007199254740993',64,'real',1),'4503599627370496.5')
assert.equal(formatNumeric(9007199254740992,64,'unsigned'),'unknown')
assert.equal(formatNumeric('1',1000000000,'hex'),'unknown')
assert.equal(formatNumeric('1',8,'real',1000000000),'unknown')
console.log('numeric format ok')
