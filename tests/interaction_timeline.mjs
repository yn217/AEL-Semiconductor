import assert from 'node:assert/strict'
import {timelineGrid,timelineWaves} from '../viewer/features/operation-combination/interaction-preview.mjs'

// Full read/write at one edge and a write at the following edge remain
// separate from the recorded pre/sample/post observations.
{
  const steps=[{id:'S0',edge:0,domainRef:'CLK'},{id:'S1',edge:1,domainRef:'CLK'}]
  const occurrences=[{operationId:'R',phaseId:'accept',stepRef:'S0',samplingPhase:'sample'},
    {operationId:'W',phaseId:'accept',stepRef:'S0',samplingPhase:'sample'},
    {operationId:'W',phaseId:'accept',stepRef:'S1',samplingPhase:'pre'},
    {operationId:'X',phaseId:'request',stepRef:'S1',samplingPhase:null}]
  const expectations=[{observable:'occupancy',stepRef:'S0',phase:'pre',value:'8'},
    {observable:'occupancy',stepRef:'S0',phase:'post',value:'7'},
    {observable:'occupancy',stepRef:'S1',phase:'post',value:'8'}]
  const grid=timelineGrid({steps,occurrences,expectations})
  const ops=grid.rows.find(r=>r.kind==='operation').cells
  assert.equal(ops.get(2).length,2)
  assert.equal(ops.get(5).length,1)
  assert.deepEqual(grid.unplacedOccurrences,[occurrences[3]])
  const occupancy=grid.rows.find(r=>r.label==='occupancy').cells
  assert.deepEqual([occupancy.get(1)[0].value,occupancy.get(3)[0].value,occupancy.get(7)[0].value],['8','7','8'])
}

const grid=timelineGrid({
  steps:[{id:'S2',edge:9,domainRef:'CLK',stimuli:{rd:'0'}},
    {id:'S1',edge:3,domainRef:'CLK',stimuli:{rd:'1'}}],
  occurrences:[{stepRef:'S1',operationId:'READ',phaseId:'request'}],
  expectations:[{id:'E1',stepRef:'S2',phase:'post',observable:'count',value:'0'},
    {id:'E2',stepRef:'S1',phase:'pre',observable:'count',value:'1'}]
})
assert.deepEqual(grid.steps.map(s=>s.edge),[3,9])
assert.deepEqual([...grid.gaps],[[1,{first:4,last:8}]])
assert.equal(timelineGrid({steps:[
  {id:'A',edge:1,domainRef:'CLK'},{id:'B',edge:2,domainRef:'CLK'},
  {id:'C',edge:10,domainRef:'OTHER'}
]}).gaps.size,0)
assert.deepEqual(grid.columns,['input','pre','sample','post'])
const input=grid.rows.find(r=>r.kind==='input')
assert.deepEqual(input.cells.get(0),[{value:'1'}])
assert.equal(input.cells.has(1),false)
const count=grid.rows.find(r=>r.kind==='expectation')
assert.equal(count.cells.get(1)[0].expectation.id,'E2')
assert.equal(count.cells.get(7)[0].expectation.id,'E1')
assert.equal(count.cells.has(6),false)
const waves=timelineWaves(grid)
assert.deepEqual(waves.find(w=>w.kind==='input').points.map(p=>[p.edge,p.level]),[[3,1],[9,0]])
assert.equal(waves.filter(w=>w.label==='count').length,2)
assert.equal(waves.find(w=>w.phase==='post').points[0].expectation.id,'E1')
input.cells.get(0).push({value:'0'})
assert.deepEqual(timelineWaves(grid).find(w=>w.kind==='input').points.map(p=>p.edge),[9])
console.log('Interaction timeline: PASS')

// The same operation in two transactions must stay distinguishable in the operation row.
const stacked=timelineGrid({steps:[{id:'S0',edge:0,domainRef:'CLK'}],
  occurrences:[{stepRef:'S0',operationId:'WRITE',phaseId:'request',transactionRef:'T1'},
    {stepRef:'S0',operationId:'WRITE',phaseId:'request',transactionRef:'T2'},
    {stepRef:'S0',operationId:'READ',phaseId:'request'}],expectations:[]})
assert.deepEqual(stacked.rows.find(r=>r.kind==='operation').cells.get(2).map(c=>c.value),
  ['WRITE · request · T1','WRITE · request · T2','READ · request'])
console.log('Interaction timeline transactions: PASS')

// Same operation, same (absent) transaction, different resources must differ in the operation row.
const resources=timelineGrid({steps:[{id:'S0',edge:0,domainRef:'CLK'}],
  occurrences:[{stepRef:'S0',operationId:'WRITE',phaseId:'request',resourceLabel:'R1'},
    {stepRef:'S0',operationId:'WRITE',phaseId:'request',resourceLabel:'R2'},
    {stepRef:'S0',operationId:'WRITE',phaseId:'request'}],expectations:[]})
assert.deepEqual(resources.rows.find(r=>r.kind==='operation').cells.get(2).map(c=>c.value),
  ['WRITE · request · R1','WRITE · request · R2','WRITE · request'])
console.log('Interaction timeline resources: PASS')

// Accepted label fields (transactionLabel, resourceLabels) must reach the operation row, and an empty resource list adds nothing.
const labelled=timelineGrid({steps:[{id:'S0',edge:0,domainRef:'CLK'}],
  occurrences:[{stepRef:'S0',operationId:'WRITE',phaseId:'request',transactionRef:'T1',transactionLabel:'Tx-A',resourceLabels:['R1','R2']},
    {stepRef:'S0',operationId:'WRITE',phaseId:'request',transactionRef:'T1',transactionLabel:'Tx-A',resourceLabels:['R2','R2'],resourceLabel:'R2'},
    {stepRef:'S0',operationId:'WRITE',phaseId:'request',transactionRef:'T1',resourceLabels:[]}],expectations:[]})
assert.deepEqual(labelled.rows.find(r=>r.kind==='operation').cells.get(2).map(c=>c.value),
  ['WRITE · request · Tx-A · R1 · R2','WRITE · request · Tx-A · R2','WRITE · request · T1'])
console.log('Interaction timeline labels: PASS')

