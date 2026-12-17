import assert from 'node:assert/strict'
import {timelineGrid} from '../viewer/interaction-preview.mjs'

const grid=timelineGrid({
  steps:[{id:'S2',edge:9,domainRef:'CLK',stimuli:{rd:'0'}},
    {id:'S1',edge:3,domainRef:'CLK',stimuli:{rd:'1'}}],
  occurrences:[{stepRef:'S1',operationId:'READ',phaseId:'request'}],
  expectations:[{id:'E1',stepRef:'S2',phase:'post',observable:'count',value:'0'},
    {id:'E2',stepRef:'S1',phase:'pre',observable:'count',value:'1'}]
})
assert.deepEqual(grid.steps.map(s=>s.edge),[3,9])
assert.deepEqual(grid.columns,['input','pre','sample','post'])
const input=grid.rows.find(r=>r.kind==='input')
assert.deepEqual(input.cells.get(0),[{value:'1'}])
assert.equal(input.cells.has(1),false)
const count=grid.rows.find(r=>r.kind==='expectation')
assert.equal(count.cells.get(1)[0].expectation.id,'E2')
assert.equal(count.cells.get(7)[0].expectation.id,'E1')
assert.equal(count.cells.has(6),false)
console.log('Interaction timeline: PASS')
