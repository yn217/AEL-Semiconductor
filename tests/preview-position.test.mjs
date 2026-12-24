import assert from 'node:assert/strict'
import {utf8OffsetAt} from '../viewer/services/index-preview.mjs'

const text='甲😀乙\r\nZ'
assert.equal(utf8OffsetAt(text,0),0)
assert.equal(utf8OffsetAt(text,1),3)
assert.equal(utf8OffsetAt(text,2),3) // Do not split the surrogate pair.
assert.equal(utf8OffsetAt(text,3),7)
assert.equal(utf8OffsetAt(text,6),12)
assert.equal(utf8OffsetAt(text,99),13)
