import assert from 'node:assert/strict'
import {compareOccurrencePair,crossDomainMarker,registeredTemporalRelations} from '../viewer/features/operation-combination/interaction-preview.mjs'

const steps=new Map([['S0',{domainRef:'clk',edge:0}],['S1',{domainRef:'clk',edge:1}],
  ['S2',{domainRef:'other',edge:0}]])
const a={id:'A',stepRef:'S0',transactionLabel:'T1',resourceLabel:'a'}
const b={id:'B',stepRef:'S1',transactionLabel:'T2',resourceLabel:'b'}
const relations=[{leftLabel:'a',rightLabel:'alias',kind:'same'},
  {leftLabel:'alias',rightLabel:'b',kind:'distinct'}]
assert.deepEqual(compareOccurrencePair(a,b,steps,relations),{timing:'before',transaction:'distinct',resource:'distinct',sampleOrder:'before'})
assert.deepEqual(compareOccurrencePair(b,a,steps,relations),{timing:'after',transaction:'distinct',resource:'distinct',sampleOrder:'after'})
assert.deepEqual(compareOccurrencePair(a,{...b,stepRef:'S2',transactionLabel:'T1',resourceLabel:'alias'},steps,relations),
  {timing:'cross_domain_unexpanded',transaction:'same',resource:'same',sampleOrder:'unknown'})
assert.equal(compareOccurrencePair(a,{...b,resourceLabel:'alias'},steps,[],
  {a:'a',alias:'a'},[]).resource,'same')
assert.equal(compareOccurrencePair(a,b,steps,[],{a:'root-a',b:'root-b'},
  [['root-a','root-b']]).resource,'distinct')
assert.equal(compareOccurrencePair(a,{...b,resourceLabel:undefined},steps,relations).resource,'unbound')
assert.equal(compareOccurrencePair(a,a,steps,relations),null)
// Identical start-edge ordering can represent a declared overlap or an
// intervention. Preserve the declaration and its direction on reverse lookup.
const endpoints={A:{edge:0},B:{edge:2},AE:{edge:5},BE:{edge:4}}
const interval={from:'A',to:'B',fromEnd:'AE',toEnd:'BE',domainRef:'CLK',kind:'interrupted_by'}
assert.deepEqual(registeredTemporalRelations('B','A',[interval],endpoints),[
  {kind:'interrupted_by',from:'A',to:'B',domain:'CLK',intervals:[[0,5],[2,4]],offset:null}])
assert.equal(registeredTemporalRelations('A','B',[{...interval,kind:'overlap'}],endpoints)[0].kind,'overlap')
assert.deepEqual(registeredTemporalRelations('A','BE',[interval],endpoints),[])
assert.deepEqual(registeredTemporalRelations('A','B',[
  {from:'A',to:'B',kind:'before',domainRef:'CLK',minOffset:1,maxOffset:3}],endpoints)[0].offset,[1,3])
assert.equal(crossDomainMarker({crossDomain:true}),' · 別domain・時刻未展開')
assert.equal(crossDomainMarker({crossDomain:null}),'')
