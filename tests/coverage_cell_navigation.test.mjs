import test from 'node:test'
import assert from 'node:assert/strict'
import {coverageCellDestination} from '../viewer/services/coverage-dashboard.mjs'
test('sparse coverage matrix navigates only populated cells',()=>{
  const cells=new Map([['0,0','A'],['0,3','B'],['2,3','C'],['4,3','D']])
  assert.equal(coverageCellDestination(cells,0,0,'ArrowRight'),'B')
  assert.equal(coverageCellDestination(cells,0,3,'ArrowDown'),'C')
  assert.equal(coverageCellDestination(cells,2,3,'Home',{control:true}),'A')
  assert.equal(coverageCellDestination(cells,2,3,'End',{control:true}),'D')
  assert.equal(coverageCellDestination(cells,0,0,'ArrowUp'),null)
})
