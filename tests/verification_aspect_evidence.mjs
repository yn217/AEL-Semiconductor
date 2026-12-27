import test from 'node:test'
import assert from 'node:assert/strict'
import {verificationAspectEvidence} from '../viewer/features/verification-plan/verification-aspect-evidence.mjs'
const ctx={preconditions:[{id:'P',text:'empty'}],stimulus:[{id:'S',event:'edge',action:'read',repeat:2}],
  expected:[{id:'C',timing:'next edge',expected:'hold',observables:['ptr'],stimulusRef:'S'}]}
test('shows only recorded plan facts for the selected aspect',()=>{
  assert.deepEqual(verificationAspectEvidence(ctx,'precondition'),['P · empty'])
  assert.deepEqual(verificationAspectEvidence(ctx,'observation'),['C · ptr'])
  assert.deepEqual(verificationAspectEvidence(ctx,'reset'),[])
  assert.deepEqual(verificationAspectEvidence(ctx,'sample_phase'),['C · next edge'])
})
test('bounds displayed facts without implying evidence of execution',()=>{
  assert.deepEqual(verificationAspectEvidence({preconditions:[{id:'A',text:'a'},{id:'B',text:'b'}]},'precondition',1),
    ['A · a','ほか 1 件'])
})
