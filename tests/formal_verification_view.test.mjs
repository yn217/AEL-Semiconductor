import assert from 'node:assert/strict'
import {formalLane,simLane,compareModel} from '../viewer/features/verification-plan/formal-verification.mjs'
const r={propertyRef:'P',normalizedStatus:'falsified',acceptance:'falsified',outOfScope:[{kind:'blackbox',ref:'u'}],
 counterexample:{steps:[{step:0,domain:'clk',signals:[{symbol:'a',value:1}]},{step:1,domain:null,signals:[{symbol:'b',value:null}]}],
 initialState:null,assumptionRefs:['A1'],violatedProperty:'P',unknown:['initialState']}}
const m=compareModel(r,'text',[])
assert.equal(m.lanes.formal.origin,'formal');assert.equal(m.lanes.simulation.origin,'simulation')
assert.equal(m.lanes.simulation.available,false)
assert.equal(m.lanes.formal.steps[1].domain,'unknown');assert.equal(m.lanes.formal.steps[1].signals[0].value,'unknown')
assert.equal(m.lanes.formal.initialState,'unknown');assert.deepEqual(m.left.assumptions,['A1'])
assert.equal(m.right.outOfScope.length,1)
assert.equal(formalLane({}).available,false)
assert.equal(simLane([1]).available,true)
console.log('ok')
