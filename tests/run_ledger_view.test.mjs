import test from 'node:test'
import assert from 'node:assert/strict'
import {ledgerGroups,ledgerPage,ledgerDetail,queueActions,queueSummary,attemptInspection,inspectionLists} from '../viewer/services/run-ledger-view.mjs'

test('attempts, staged output and committed results stay separate',()=>{
  const groups=ledgerGroups({attempts:[{state:'DONE'}],staged:[{key:'A'}],committed:[],remaining:['A']})
  assert.equal(groups.find(g=>g.key==='committed').items.length,0)
  assert.equal(groups.find(g=>g.key==='remaining').items[0],'A')
  assert.equal(groups.find(g=>g.key==='attempts').items.length,1)
})
test('pages are bounded and detail excludes raw payload',()=>{
  const page=ledgerPage(Array.from({length:28},(_,i)=>i),25)
  assert.deepEqual(page.items,[25,26,27])
  assert.equal(page.next,null)
  assert.equal(page.previous,0)
  assert.deepEqual(ledgerDetail({attempt_id:'A',state:'RUNNING',payload:'private'}),{attempt_id:'A',state:'RUNNING'})
})

test('queue controls respect live attempts and count committed obligations only',()=>{
  assert.deepEqual(queueActions({initialized:true,state:'PAUSE_REQUESTED'}),['cancel'])
  assert.deepEqual(queueActions({initialized:true,state:'PAUSED'}),['resume','cancel'])
  assert.deepEqual(queueActions({initialized:true,state:'RUNNING'}),['pause','cancel'])
  assert.deepEqual(queueActions({initialized:true,state:'CANCEL_REQUESTED'}),['confirm-cancel'])
  assert.deepEqual(queueActions({initialized:true,state:'COMPLETE'}),[])
  assert.deepEqual(queueSummary({committed:[{key:'A'}],remaining:['B'],staged:[{key:'B'}],
    attempts:[{state:'COMMITTED'},{state:'RUNNING'}]}),
    {committed:1,remaining:1,expected:2,attempts:2,active:1})
})

test('attempt inspection keeps missing and quarantined IDs separate without exposing raw output',()=>{
  const data={committed:[{key:'A',attempt_id:'T1'}],staged:[{key:'B',attempt_id:'T2'}],
    structuredChecks:[{attempt:'T2',counts:{expected:3,accepted:1,missing:2},missing:['B','C'],
      semanticReview:'PENDING',quarantined:[{line:2,code:'BAD',obligationId:'C',detail:'secret'}],
      diagnostics:[{code:'DUPLICATE',obligationId:'B',raw:'secret'}],adapterLog:'secret'}],
    diagnostics:[{attempt_id:'T2',kind:'missing',evidence:'secret'}]}
  const view=attemptInspection(data,'T2')
  assert.equal(view.committed,0)
  assert.equal(view.staged,1)
  assert.deepEqual(view.checks[0].missing,['B','C'])
  assert.equal(view.checks[0].semanticReview,'PENDING')
  assert.ok(!JSON.stringify(view).includes('secret'))
  assert.equal(attemptInspection(data,'T1').checks.length,0)
})

test('all quarantined and diagnostic entries remain pageable across checks',()=>{
  const checks=[0,1].map(index=>({missing:[],quarantined:Array.from({length:20},(_,i)=>({line:i,code:'Q'+index})),
    diagnostics:[{code:'D'+index}]}))
  const lists=inspectionLists({checks,diagnostics:[{kind:'failure'}]})
  const quarantine=lists.find(list=>list.key==='quarantined').items
  assert.equal(quarantine.length,40)
  assert.deepEqual(ledgerPage(quarantine,25).items.at(-1),{check:2,value:{line:19,code:'Q1'}})
  assert.equal(lists.find(list=>list.key==='diagnostics').items.length,2)
  assert.equal(lists.find(list=>list.key==='attemptDiagnostics').items.length,1)
})
