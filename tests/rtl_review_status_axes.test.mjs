import assert from 'node:assert/strict'
import test from 'node:test'
import {reviewStatusAxes} from '../viewer/features/spec-rtl/semantic-review.mjs'

const values=(context,judgment)=>Object.fromEntries(reviewStatusAxes(context,judgment).map(x=>[x.axis,x.value]))
test('linked does not imply semantic, formal or execution success',()=>{
  assert.deepEqual(values({linkState:'LINKED'},{state:'UNKNOWN',freshness:'NONE',version:0}),
    {link:'LINKED',semantic:'UNKNOWN',formal:'未関連付け',execution:'未関連付け',human:'未記録'})
  assert.deepEqual(values({linkState:'LINKED'},{state:'MISMATCH',freshness:'CURRENT',version:1}),
    {link:'LINKED',semantic:'MISMATCH',formal:'未関連付け',execution:'未関連付け',human:'記録済み'})
})
test('old human decisions cannot appear as current',()=>{
  assert.equal(values({linkState:'STALE'},{state:'MATCH',freshness:'STALE',version:1}).semantic,'UNKNOWN')
  assert.equal(values({linkState:'STALE'},{state:'MATCH',freshness:'STALE',version:1}).human,'未記録')
  assert.equal(values({linkState:'STALE'},{state:'MATCH',freshness:'CURRENT',version:1}).semantic,'UNKNOWN')
})

test('requirement execution is scoped and never implies aspect or formal success',()=>{
  const context={linkState:'LINKED',requirement:{id:'R1'},
    requirementExecution:{scope:'requirement',requirementId:'R1',state:'pass'}}
  const axes=values(context,{state:'UNKNOWN',freshness:'NONE'})
  assert.equal(axes.execution,'要求 R1 · pass')
  assert.equal(axes.semantic,'UNKNOWN')
  assert.equal(axes.formal,'未関連付け')
  assert.equal(values({...context,linkState:'STALE'},{}).execution,'未関連付け')
  assert.equal(values({...context,requirement:{id:'R2'}},{}).execution,'未関連付け')
})
