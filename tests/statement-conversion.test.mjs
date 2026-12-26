import test from 'node:test'
import assert from 'node:assert/strict'
import {formatStatement,parseStatement} from '../viewer/features/gap-review/statement-conversion.mjs'

test('explicit statement format round trips conditions and observations',()=>{
  const value={condition:'default',acceptance:[{id:'AC-1',condition:'empty && rd_en',expected:'no read',
    timing:'sample[n]',observables:['rd_ptr','rd_accept'],exceptions:['reset']}]}
  assert.deepEqual(parseStatement(formatStatement(value)),value)
})

test('free prose, duplicate IDs and unknown fields are not converted',()=>{
  for(const text of ['FIFO is empty','AC-1\n期待結果　hold\n未知　x','AC-1\n期待結果　hold\n\nAC-1\n期待結果　reset'])
    assert.throws(()=>parseStatement(text))
})
