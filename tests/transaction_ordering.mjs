import assert from 'node:assert/strict'
import {orderingView,compareReports} from '../viewer/features/waveform/transaction-ordering.mjs'
const res={snapshot:'s1',profile:'p',timeline:{A:[{seq:1,kind:'accept'}]},outstandingSet:['A#0.1'],
  findings:[{kind:'duplicate-response',id:'A'},{kind:'unknown',id:'B'}]}
assert.equal(orderingView(null).state,'unknown')
assert.equal(orderingView(res,{snapshot:'s2',profile:'p'}).state,'stale')
assert.equal(orderingView(res,{snapshot:'s1',profile:'p'}).state,'unknown')
assert.equal(orderingView({...res,findings:[]}).state,'ok')
assert.equal(compareReports(res,null).state,'unknown')
const c=compareReports(res,[{kind:'duplicate-response',id:'A'},{kind:'extra-response',id:'C'}])
assert.deepEqual(c.match,['A:duplicate-response'])
assert.deepEqual(c.reportOnly,['C:extra-response'])
console.log('ok')
