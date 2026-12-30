import assert from 'node:assert/strict'
import {createReviewSessionMeasurement} from '../viewer/features/spec-rtl/review-session-measurement.mjs'
let time=0
const m=createReviewSessionMeasurement(()=>time)
m.start()
m.select('A');m.pointer(0,0);m.pointer(3,4)
m.scroll('queue',10);m.scroll('queue',20);m.scroll('queue',5)
m.blur();m.select('B');m.select('A')
assert.equal(m.complete('B'),false)
for(let i=0;i<100;i++){
  if(i)m.select('REQ-'+i)
  time+=10
  assert.equal(m.complete(i?'REQ-'+i:'A'),true)
}
const report=m.stop()
assert.equal(report.targetReached,true)
assert.equal(report.completed,100)
assert.equal(report.interrupted,2)
assert.equal(report.revisits,1)
assert.equal(report.pointerDistancePx,5)
assert.equal(report.scrollReversals,1)
assert.equal(report.focusLoss,1)
assert.equal(report.selectionMismatches,1)
assert.equal(report.decisionMs.p95,10)
time+=100
assert.equal(m.report().elapsedMs,1000)
