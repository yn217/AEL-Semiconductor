import assert from 'node:assert/strict'
import {comparePatterns,relatedPatternCandidates} from '../viewer/features/verification-plan/pattern-comparison.mjs'

const a={id:'VP-A',preconditions:[{id:'P1',text:'empty'}],
  stimulus:[{id:'S1',event:'clk',action:'read'},{id:'S2',event:'clk',action:'write'}],
  expected:[{id:'C1',stimulusRef:'S1',timing:'edge',expected:'hold',observables:['ptr'],obligationRefs:['O1']}]}
const b=structuredClone(a)
b.id='VP-B';b.stimulus[0].id='X';b.expected[0].stimulusRef='X'
assert.ok(comparePatterns(a,b).every(x=>x.equal))
b.expected[0].timing='next edge';b.expected[0].observables=['data']
assert.deepEqual(comparePatterns(a,b).filter(x=>!x.equal).map(x=>x.field),['expected','observables'])
b.stimulus.reverse()
assert.equal(comparePatterns(a,b).find(x=>x.field==='stimulus').equal,false)
assert.deepEqual(relatedPatternCandidates(a,[a,b,{...b,id:'VP-C',expected:[]}]).map(x=>x.pattern.id),['VP-B'])
assert.equal(relatedPatternCandidates(a,[b],0).length,0)
const sameStimulus=structuredClone(a)
sameStimulus.id='VP-D';sameStimulus.expected[0].obligationRefs=[]
sameStimulus.expected[0].observables=['data']
assert.equal(relatedPatternCandidates(a,[sameStimulus])[0].comparison.find(x=>x.field==='observables').equal,false)
