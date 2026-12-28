import test from 'node:test'
import assert from 'node:assert/strict'
import {createLongTaskTracker} from '../viewer/rendering/render-metrics.mjs'

test('long task telemetry bounds samples and excludes attribution',()=>{
  let callback,stopped=false
  class Observer {
    static supportedEntryTypes=['longtask']
    constructor(cb){callback=cb}
    observe(options){assert.equal(options.type,'longtask')}
    disconnect(){stopped=true}
  }
  const tracker=createLongTaskTracker(Observer,2)
  callback({getEntries:()=>[60,70,80].map(duration=>({duration,name:'private URL'}))})
  const report=tracker.report()
  assert.equal(report.count,3);assert.equal(report.dropped,1)
  assert.equal(report.distribution.maxMs,80)
  assert.ok(!JSON.stringify(report).includes('private'))
  tracker.reset();assert.equal(tracker.report().count,0)
  tracker.stop();assert.ok(stopped)
  assert.equal(createLongTaskTracker(null).report().supported,false)
})
