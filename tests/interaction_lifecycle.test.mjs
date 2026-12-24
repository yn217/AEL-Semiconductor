import assert from 'node:assert/strict'
import {lifecycleRows,lifecycleSection} from '../viewer/features/operation-combination/interaction-preview.mjs'

const m=(eventId,kind,order)=>({eventId,kind,order,orderKnown:order!==undefined})
const rows=lifecycleRows({transactions:[
  {transactionKey:['I1','aw','ID7',0,null],state:'pre_accept',markers:[m('q','request',1)],findings:[]},
  {transactionKey:['I1','aw','ID7',0,1],state:'aborted',markers:[m('a','accept',2),m('x','abort',3),m('r','release')],
    findings:[{obligationRef:'release',status:'pending'}]},
  {transactionKey:['I1','aw','ID7',0,2],state:'accepted',markers:[m('a2','accept',2),m('c','complete',3)],findings:[]}
]})
assert.equal(rows.length,3)
assert.deepEqual(rows[0].markers.map(x=>x.label),['受付前 (request)'])
assert.match(rows[0].key,/\(未受付\)/)
assert.deepEqual(rows[1].markers.map(x=>x.kind),['accept','abort','release'])
assert.equal(rows[1].markers[2].order,null)
assert.deepEqual(rows[1].findings,['release · pending'])
assert.deepEqual(rows[2].markers.map(x=>x.kind),['accept'])
assert.notEqual(rows[1].key,rows[2].key)
assert.deepEqual(lifecycleRows(undefined),[])
assert.deepEqual(lifecycleRows({}),[])
assert.equal(lifecycleSection(undefined),null)
console.log('ok')
