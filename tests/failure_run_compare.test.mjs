import test from 'node:test'
import assert from 'node:assert/strict'
import {compareRunConditions} from '../viewer/features/contracts/failure-analysis.mjs'

test('run comparison preserves missing and changed configuration',()=>{
  const a={manifest:{inputs:[{id:'RTL',hash:'a'}],tool:{name:'sim',version:'1'},seed:0,profileId:'p'}}
  const b={manifest:{inputs:[{hash:'b',id:'RTL'}],tool:{version:'1',name:'sim'},seed:0}}
  assert.deepEqual(compareRunConditions(a,b),{inputs:'different',tool:'same',seed:'same',profileId:'unknown'})
  assert.equal(compareRunConditions({manifest:{inputs:[]}},{manifest:{inputs:[]}}).inputs,'unknown')
})
