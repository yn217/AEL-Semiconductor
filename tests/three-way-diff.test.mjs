import test from 'node:test'
import assert from 'node:assert/strict'
import {threeWayChanges} from '../viewer/features/spec-rtl/three-way-diff.mjs'

// Large documents retain separate, correctly located changes after trimming.
{
  const base=Array.from({length:10000},(_,i)=>`line ${i}\n`)
  const current=[...base],draft=[...base]
  current[1200]='current\n';draft[8700]='draft\n'
  const changes=threeWayChanges(base.join(''),current.join(''),draft.join(''))
  assert.deepEqual(changes.map(c=>[c.startLine,c.state,c.coarse]),
    [[1201,'current',false],[8701,'draft',false]])
  current[9200]='second current\n';draft[4500]='second draft\n'
  const separated=threeWayChanges(base.join(''),current.join(''),draft.join(''))
  assert.deepEqual(separated.map(c=>[c.startLine,c.state,c.coarse]),
    [[1201,'current',false],[4501,'draft',false],[8701,'draft',false],[9201,'current',false]])
}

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
  assert.equal(change.coarse,false)
  assert.equal(change.startLine,1001)
  assert.equal(change.base,'')
  assert.equal(change.current,'current')
  assert.equal(change.draft,'draft')
  const [replacement]=threeWayChanges(base,'b\n'.repeat(1000),base)
  assert.equal(replacement.coarse,true)
  assert.equal(replacement.base,base)
})
