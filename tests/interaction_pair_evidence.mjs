import assert from 'node:assert/strict'
import {compareOccurrencePair,crossDomainMarker} from '../viewer/features/operation-combination/interaction-preview.mjs'

const steps=new Map([['S0',{domainRef:'clk',edge:0}],['S1',{domainRef:'clk',edge:1}],
  ['S2',{domainRef:'other',edge:0}]])
const a={id:'A',stepRef:'S0',transactionLabel:'T1',resourceLabel:'a'}
const b={id:'B',stepRef:'S1',transactionLabel:'T2',resourceLabel:'b'}
const relations=[{leftLabel:'a',rightLabel:'alias',kind:'same'},
  {leftLabel:'alias',rightLabel:'b',kind:'distinct'}]
assert.deepEqual(compareOccurrencePair(a,b,steps,relations),{timing:'before',transaction:'distinct',resource:'distinct'})
assert.deepEqual(compareOccurrencePair(b,a,steps,relations),{timing:'after',transaction:'distinct',resource:'distinct'})
assert.deepEqual(compareOccurrencePair(a,{...b,stepRef:'S2',transactionLabel:'T1',resourceLabel:'alias'},steps,relations),
  {timing:'cross_domain_unexpanded',transaction:'same',resource:'same'})
assert.equal(compareOccurrencePair(a,{...b,resourceLabel:undefined},steps,relations).resource,'unbound')
assert.equal(compareOccurrencePair(a,a,steps,relations),null)
assert.equal(crossDomainMarker({crossDomain:true}),' · 別domain・時刻未展開')
assert.equal(crossDomainMarker({crossDomain:null}),'')
