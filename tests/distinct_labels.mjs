import assert from 'node:assert/strict'
import {distinctLabels} from '../viewer/components/distinct-labels.mjs'

const a='top.'+'a'.repeat(40)+'X'+'z'.repeat(40)
const b='top.'+'a'.repeat(40)+'Y'+'z'.repeat(40)
const labels=distinctLabels([a,b,'short',a])
assert.notEqual(labels.get(a),labels.get(b))
assert.equal(labels.get('short'),'short')
assert.ok(Array.from(labels.get(a)).length<=36)
assert.deepEqual([...distinctLabels([b,a]).entries()].sort(),[...distinctLabels([a,b]).entries()].sort())
