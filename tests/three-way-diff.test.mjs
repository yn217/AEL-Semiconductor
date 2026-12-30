import test from 'node:test'
import assert from 'node:assert/strict'
import {threeWayChanges} from '../viewer/features/spec-rtl/three-way-diff.mjs'

test('three-way changes distinguish independent, identical and conflicting edits',()=>{
  const base='a\nb\nc\nd\ne\nf\ng\n'
  const changes=threeWayChanges(base,'A\nb\nc\nd\ne\nF\ng\n','a\nb\nC\nd\ne\nX\ng\n')
  assert.equal(changes[0].state,'current')
  assert.equal(changes[1].state,'draft')
  assert.equal(changes[2].state,'conflict')
  assert.equal(threeWayChanges('a\n','b\n','b\n')[0].state,'same')
  assert.equal(threeWayChanges('a\n','a\nx\n','a\ny\n')[0].state,'conflict')
  assert.equal(threeWayChanges(base,base,base).length,0)
  assert.equal(threeWayChanges(null,base,base),null)
})

test('large comparisons retain exact content without a quadratic table',()=>{
  const base='a\n'.repeat(1000),current=base+'current',draft=base+'draft'
  const [change]=threeWayChanges(base,current,draft)
  assert.equal(change.coarse,true)
  assert.equal(change.base,base)
  assert.equal(change.current,current)
  assert.equal(change.draft,draft)
})
