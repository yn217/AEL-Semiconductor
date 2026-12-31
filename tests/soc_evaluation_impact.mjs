import assert from 'node:assert/strict'
import {impactFrom} from '../viewer/features/contracts/soc-evaluation-fixture.mjs'

const scenario={kind:'multi-ip-impact',records:[
  ...[['a','arb'],['b','noc'],['c','fifo'],['d','fifo']].map(([id,ip])=>({id,stage:'rtl',instancePath:id,ip,snapshot:'S1'})),
  ...[['ab','a','b'],['bc','b','c'],['ca','c','a']].map(([id,from,to])=>({id,stage:'connection',from,to})),
]}
assert.deepEqual(impactFrom(scenario,'a').affected.map(x=>x.instancePath),['b','c'])
assert.deepEqual(impactFrom(scenario,'d').affected,[])
assert.equal(impactFrom(scenario,'missing').status,'unknown')
assert.equal(impactFrom({...scenario,records:[...scenario.records,{id:'other',stage:'rtl',snapshot:'S2'}]},'a').status,'unknown')
