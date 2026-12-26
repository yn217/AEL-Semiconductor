import test from 'node:test'
import assert from 'node:assert/strict'
import {booleanCombinationPage} from '../viewer/features/gap-review/boolean-combinations.mjs'

test('pages cover every selected scalar combination without expected values',()=>{
  const names=Array.from({length:8},(_,i)=>'s'+i), rows=[]
  for(let start=0;;){
    const page=booleanCombinationPage(names,start)
    rows.push(...page.rows)
    if(page.next===null)break
    start=page.next
  }
  assert.equal(rows.length,256)
  assert.equal(new Set(rows.map(row=>row.expression)).size,256)
  assert.deepEqual(rows[0].values,Array(8).fill(0))
  assert.deepEqual(rows.at(-1).values,Array(8).fill(1))
  assert.throws(()=>booleanCombinationPage(['x','x']))
  assert.throws(()=>booleanCombinationPage(['x || y']))
})
