import test from 'node:test'
import assert from 'node:assert/strict'
import {compareEvidenceRuns} from '../viewer/features/verification-plan/result-evidence-audit.mjs'
import {endpointTraceSelection} from '../viewer/features/waveform/signal-dataflow.mjs'
import {createAiDecisionSession} from '../viewer/features/ai-review/ai-judgment-evidence.mjs'

test('run comparison includes revision and timing fields without object key-order differences',()=>{
  const left={manifest:{rtlDigest:'a',timebase:{unit:'ns',scale:1}}}
  const right={manifest:{rtlDigest:'b',timebase:{scale:1,unit:'ns'}}}
  const fields=new Map(compareEvidenceRuns(left,right).map(row=>[row.key,row.state]))
  assert.equal(fields.get('rtlDigest'),'changed')
  assert.equal(fields.get('timebase'),'same')
  assert.equal(fields.get('tbDigest'),'unknown')
})

test('trace preserves recorded bit direction and rejects dynamic or unpacked selection',()=>{
  const endpoint={instanceRef:'top.u',signalRef:'data',range:[2,7],reversed:true}
  assert.deepEqual(endpointTraceSelection(endpoint),{kind:'packed_slice',msb:2,lsb:7})
  assert.deepEqual(endpointTraceSelection({...endpoint,reversed:false}),{kind:'packed_slice',msb:7,lsb:2})
  assert.equal(endpointTraceSelection({...endpoint,dynamic:true}),null)
  assert.equal(endpointTraceSelection({...endpoint,range:['index',3]}),null)
  assert.deepEqual(endpointTraceSelection({...endpoint,range:null}),{kind:'whole'})
})

test('AI decision session can be cleared on permission loss',()=>{
  const session=createAiDecisionSession()
  session.select('claim');session.edit('claim',{decision:'hold',reason:'確認待ち'})
  session.clear()
  assert.equal(session.selected(),null)
  assert.deepEqual(session.draft('claim'),{decision:'',reason:''})
})
