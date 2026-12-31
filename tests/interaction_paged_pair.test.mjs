import assert from 'node:assert/strict'
import {occurrenceComparisonData,compareOccurrencePair} from '../viewer/features/operation-combination/interaction-preview.mjs'

const a={id:'A',stepRef:'S0',transactionLabel:'T1',resourceLabel:'line1'}
const b={id:'B',stepRef:'S50',edge:50,domainRef:'CLK',transactionLabel:'T2',resourceLabel:'line2'}
const c={id:'C',stepRef:'S51',edge:0,domainRef:'OTHER'}
const {steps,occurrences}=occurrenceComparisonData({steps:[{id:'S0',edge:0,domainRef:'CLK'}],
  occurrences:[a],relatedOccurrences:{A:{...a,edge:0,domainRef:'CLK'},B:b,C:c}})
assert.equal(occurrences.size,3)
assert.deepEqual(compareOccurrencePair(occurrences.get('A'),occurrences.get('B'),steps,
  [{kind:'distinct',leftLabel:'line1',rightLabel:'line2'}]),
  {timing:'before',transaction:'distinct',resource:'distinct',sampleOrder:'before'})
assert.equal(compareOccurrencePair(a,c,steps,[]).timing,'cross_domain_unexpanded')
assert.equal(compareOccurrencePair(a,{...b,stepRef:'missing'},steps,[]).timing,'unknown')
console.log('Paged operation pair comparison: PASS')
