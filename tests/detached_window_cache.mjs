import assert from 'node:assert/strict'
import {createDetachedWindowCache,detachedSourceKey} from '../viewer/features/spec-rtl/source-window.mjs'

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
const view={rows:['abc'],syntaxAnalysis:{tokens:[[1]]}}
cache.set('view',a,view.rows,view.syntaxAnalysis.tokens,view)
assert.equal(cache.view('view'),view)
cache.delete('view')
assert.equal(cache.view('view'),undefined)
const anchor={id:'A',snapshot:{span:{startLine:2,startColumn:1,endLine:2,endColumn:4}}}
const key=(hash='H',owner='R',primary='A',search=null)=>
  detachedSourceKey('RTL',hash,1,[anchor],false,search,192,primary,owner)
assert.equal(key(),key())
assert.notEqual(key(),key('new'))
assert.notEqual(key(),key('H','other'))
assert.notEqual(key(),key('H','R','other'))
assert.equal(key('H','R','A',true),null)
console.log('Detached window cache: PASS')
