import test from 'node:test'
import assert from 'node:assert/strict'
import {timelineGrid,timelineWaves} from '../viewer/features/operation-combination/interaction-preview.mjs'
test('independent clock domains retain separate lanes and never share an edge axis',()=>{
  const grid=timelineGrid({steps:[
    {id:'A2',edge:2,domainRef:'A',stimuli:{valid:'1'}},
    {id:'B1',edge:1,domainRef:'B',stimuli:{valid:'0'}},
    {id:'A0',edge:0,domainRef:'A',stimuli:{valid:'0'}}]})
  assert.deepEqual(grid.steps.map(s=>s.id),['A0','A2','B1'])
  assert.deepEqual(grid.boundaries.get(2),{from:'A',to:'B'})
  assert.deepEqual([...grid.gaps],[[1,{first:1,last:1}]])
  assert.deepEqual(grid.rows.map(r=>r.domain).sort(),['A','B'])
  assert.deepEqual(timelineWaves(grid).map(r=>r.domain).sort(),['A','B'])
})
