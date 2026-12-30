import test from 'node:test'
import assert from 'node:assert/strict'
import {verificationAspectEvidence,svaAspectEvidence} from '../viewer/features/verification-plan/verification-aspect-evidence.mjs'
const ctx={preconditions:[{id:'P',text:'empty'}],stimulus:[{id:'S',event:'edge',action:'read',repeat:2}],
  expected:[{id:'C',timing:'next edge',expected:'hold',observables:['ptr'],stimulusRef:'S'}]}

test('SVA evidence follows the selected aspect without inventing execution',()=>{
  const span={startLine:3,endLine:3}
  const property={components:{clock:{text:'posedge clk',span},antecedent:{text:'empty',span},
    implication:'|->',temporal:[{kind:'delay',text:'##1',span}]}}
  assert.deepEqual(svaAspectEvidence(property,'sample_phase'),[{label:'clock',text:'posedge clk',span}])
  assert.equal(svaAspectEvidence(property,'vacuity')[0].text,'empty')
  assert.equal(svaAspectEvidence(property,'latency')[1].text,'##1')
  assert.deepEqual(svaAspectEvidence(property,'transaction_id'),[])
  const assertion={reference:{status:'local_declaration'},components:{expression:{text:'p',span}},
    referencedProperty:{name:'p',components:property.components}}
  assert.deepEqual(svaAspectEvidence(assertion,'vacuity'),[{label:'p · antecedent',text:'empty',span}])
  assert.deepEqual(svaAspectEvidence(assertion,'oracle'),[])
})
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

test('sampling time does not imply latency or comparison policy',()=>{
  assert.deepEqual(verificationAspectEvidence(ctx,'latency'),[])
  assert.deepEqual(verificationAspectEvidence(ctx,'comparison_mask'),[])
  const explicit={expected:[{id:'C',timing:'edge',latency:{min:1,max:3},comparisonMask:'0xff',timeout:10}]}
  assert.deepEqual(verificationAspectEvidence(explicit,'latency'),['C · {"min":1,"max":3}'])
  assert.deepEqual(verificationAspectEvidence(explicit,'comparison_mask'),['C · 0xff'])
  assert.deepEqual(verificationAspectEvidence(explicit,'timeout'),['C · 10'])
})
