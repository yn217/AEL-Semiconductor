import test from 'node:test'
import assert from 'node:assert/strict'
import {pageWindow} from '../viewer/features/contracts/failure-analysis.mjs'

test('failure pages retain the last partial page without rendering the whole run',()=>{
  const rows=Array.from({length:205},(_,i)=>i)
  assert.deepEqual(pageWindow(rows,200),{items:[200,201,202,203,204],start:200,total:205,previous:100,next:null})
  assert.equal(pageWindow(rows).items.length,100)
  assert.equal(pageWindow(rows,900).start,200)
  assert.equal(pageWindow([]).next,null)
})
