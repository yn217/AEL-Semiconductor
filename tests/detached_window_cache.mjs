import assert from 'node:assert/strict'
import {createDetachedWindowCache} from '../viewer/features/spec-rtl/source-window.mjs'

const cache=createDetachedWindowCache({maxBytes:800,maxEntries:3})
const a=[{}], b=[{}], c=[{}]
cache.set('a',a,['abc'],[[1]])
assert.equal(cache.has('a'),true)
cache.set('b',b,['abc'],[[1]])
assert.equal(cache.get('a'),a)
cache.set('c',c,['abc'],[[1]])
assert.equal(cache.get('b'),undefined)
assert.equal(cache.get('a'),a)
assert.equal(cache.get('c'),c)
cache.set('oversized',[{}],['x'.repeat(500)])
assert.equal(cache.get('oversized'),undefined)
cache.set('tokens',[{}],['x'],[Array(20).fill(0)])
assert.equal(cache.get('tokens'),undefined)
assert.ok(cache.bytes<=800)
cache.delete('a')
assert.equal(cache.get('a'),undefined)
console.log('Detached window cache: PASS')
