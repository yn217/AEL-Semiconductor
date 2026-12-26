import test from 'node:test'
import assert from 'node:assert/strict'
import {expectedTiming,attemptState,createSelection,panelModel} from '../viewer/features/waveform/sva-assertion.mjs'

const sp=l=>({startLine:l,endLine:l,startColumn:1,endColumn:2})
const row=(op,extra={})=>({span:sp(1),components:{implication:op,
  antecedent:{span:sp(1),text:'A',truncated:false},consequent:{span:sp(1),text:'B',truncated:false},...extra}})

test('SVA-D01 overlap vs nonoverlap differ by one sample edge',()=>{
  assert.equal(expectedTiming(row('|->')).offset,0)
  assert.equal(expectedTiming(row('|=>')).offset,1)
})
test('sequence antecedent, unsupported operator and missing parts are unknown',()=>{
  const seq=row('|->',{temporal:[{kind:'DelayedSequenceExpr',span:sp(1)}]})
  assert.equal(expectedTiming(seq).status,'unknown')
  assert.equal(expectedTiming(row('#-#')).offset,null)
  assert.equal(expectedTiming({components:{}}).status,'unknown')
  assert.equal(expectedTiming(null).status,'unknown')
})
test('sampled value functions in antecedent stay single-cycle',()=>{
  const r=row('|=>',{temporal:[{kind:'InvocationExpression',span:sp(1)}]})
  assert.equal(expectedTiming(r).offset,1)
})
test('delayed consequent and malformed attempt counts are unknown',()=>{
  const r=row('|->',{consequent:{span:sp(2),text:'##2 B'},temporal:[{kind:'DelayedSequenceExpr',span:sp(2)}]})
  assert.equal(expectedTiming(r).status,'unknown')
  assert.equal(attemptState({attemptCount:3,failCount:-1}).state,'unknown')
})
test('SVA-D02..04 attempt states never become PASS by absence',()=>{
  assert.equal(attemptState({attemptCount:0}).state,'no-attempt')
  assert.equal(attemptState({attemptCount:3,nonvacuousPassCount:0,vacuousCount:3}).state,'vacuous-only')
  assert.equal(attemptState({attemptCount:3,pendingCount:1,nonvacuousPassCount:2,vacuousCount:0}).state,'pending')
  assert.equal(attemptState({attemptCount:3,nonvacuousPassCount:null,vacuousCount:null}).state,'unknown')
  assert.equal(attemptState({attemptCount:null}).state,'unknown')
  assert.equal(attemptState(null).state,'unavailable')
  assert.equal(attemptState({kind:'assume',attemptCount:2,failCount:1}).kind,'assume')
  assert.equal(attemptState({kind:'x',attemptCount:2,failCount:1}).kind,null)
  assert.equal(attemptState({attemptCount:2,failCount:1}).state,'failed')
  assert.equal(attemptState({attemptCount:2,nonvacuousPassCount:1,vacuousCount:1}).state,'nonvacuous-pass')
})
test('panel separates expected timing from measured and never shows unknown as confirmed',()=>{
  const ok=panelModel(row('|=>'),null)
  assert.equal(ok.expected.status,'derived');assert.match(ok.expected.text,/期待/)
  assert.equal(ok.measured.state,'unavailable');assert.deepEqual(ok.measured.series,[])
  const seq=panelModel(row('|->',{temporal:[{kind:'DelayedSequenceExpr',span:sp(1)}]}),{attemptCount:null})
  assert.equal(seq.expected.status,'unknown');assert.match(seq.expected.text,/^未判定/)
  assert.equal(seq.expected.offset,null);assert.equal(seq.measured.state,'unknown')
  assert.equal(panelModel(null,null).expected.status,'unknown')
  const t=panelModel(row('|->'),{attemptCount:1,nonvacuousPassCount:1,vacuousCount:0,attempts:[{time:5},{time:null},{}]})
  assert.deepEqual(t.measured.series,[{time:5}])
})
test('DEMO summary is excluded from real results',()=>{
  assert.equal(attemptState({demo:true,attemptCount:3,nonvacuousPassCount:3,vacuousCount:0}).state,'excluded-demo')
  assert.deepEqual(panelModel(row('|->'),{demo:true,attempts:[{time:1}]}).measured.series,[])
  assert.deepEqual(panelModel(row('|->'),{status:'not_run',attempts:[{time:1}]}).measured.series,[])
  assert.equal(attemptState({kind:'assume',attemptCount:1,failCount:1}).state,'constraint-violated')
  assert.equal(attemptState({kind:'cover',attemptCount:1,nonvacuousPassCount:1,vacuousCount:0}).state,'covered')
})
test('selection syncs component and rejects other snapshot/profile/instance (V59-AT-04, D06)',()=>{
  const sel=createSelection({snapshotId:'S1',profileId:'P1'})
  const r=row('|->',{clock:{span:sp(2),text:'@(posedge clk)'}})
  assert.deepEqual(sel.selectComponent(r,'clock').spans,[sp(2)])
  assert.deepEqual(sel.selectComponent(r,'disable').spans,[])
  assert.throws(()=>sel.selectComponent(r,'bogus'))
  assert.equal(sel.selectInstance({instanceRef:'top.u0',profileId:'P2'}).rejected,'profile')
  assert.equal(sel.selectInstance({instanceRef:'top.u0',profileId:'P1',snapshotId:'S2'}).rejected,'snapshot')
  sel.selectInstance({instanceRef:'top.u0',profileId:'P1'})
  const ev={snapshotId:'S1',profileId:'P1',assertionInstanceRef:'top.u0',attemptRef:'a1',time:40}
  assert.equal(sel.selectAttempt({...ev,demo:true}).rejected,'execution')
  assert.equal(sel.selectAttempt({...ev,snapshotId:'S2'}).rejected,'snapshot')
  assert.equal(sel.selectAttempt({...ev,profileId:'P2'}).rejected,'profile')
  assert.equal(sel.selectAttempt({...ev,assertionInstanceRef:'top.u1'}).rejected,'instance')
  const s=sel.selectAttempt(ev)
  assert.equal(s.attemptRef,'a1');assert.equal(s.sourceTime,40)
})
