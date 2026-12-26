import assert from 'node:assert/strict'
import {renderFormal,acceptFormalResponse} from '../viewer/features/verification-plan/formal-verification.mjs'

class El {
  constructor(tag){this.tag=tag;this.dataset={};this.children=[];this.textContent=''}
  append(...c){this.children.push(...c)}
  all(pred,out=[]){for(const c of this.children){if(pred(c))out.push(c);c.all(pred,out)}return out}
}
const doc={createElement:t=>new El(t)}
const result={taskRef:'T1',propertyRef:'P1',normalizedStatus:'falsified',acceptance:'falsified',
  outOfScope:[{kind:'blackbox',ref:'u1'}],
  counterexample:{steps:[{step:0,domain:'clk',signals:[{symbol:'a',value:1}]},{step:1,domain:null,signals:[{symbol:'b',value:null}]}],
    initialState:null,assumptionRefs:['A1'],violatedProperty:'P1',unknown:['initialState']}}
const root=renderFormal(doc,{results:[result],rejected:[{reason:'snapshot_or_profile_mismatch',taskRef:'T9'}]})
const q=f=>root.all(f)
assert.equal(q(e=>e.dataset.fvRejected==='snapshot_or_profile_mismatch').length,1)
assert.equal(q(e=>e.dataset.fvLane==='formal')[0].dataset.available,'true')
assert.equal(q(e=>e.dataset.fvLane==='simulation')[0].dataset.available,'false')
assert.match(q(e=>e.dataset.step==='1')[0].textContent,/\[unknown\] b=unknown/)
assert.match(q(e=>e.dataset.fvInitial==='')[0].textContent,/initial: unknown/)
assert.match(q(e=>e.dataset.fvSource==='')[0].textContent,/unknown/)
assert.equal(q(e=>e.dataset.kind==='blackbox').length,1)
assert.equal(q(e=>e.dataset.fvResult==='T1')[0].dataset.status,'falsified')

assert.deepEqual(acceptFormalResponse({state:'ready',status:'unknown',snapshotId:'S'},'S'),{ok:true})
assert.equal(acceptFormalResponse({state:'ready',status:'unknown',snapshotId:'X'},'S').reason,'version-mismatch')
assert.equal(acceptFormalResponse({state:'ready',status:'unknown',snapshotId:'S',profileId:'P1'},'S','P2').reason,'profile-mismatch')
assert.equal(acceptFormalResponse({state:'ready',status:'bogus',snapshotId:'S'},'S').reason,'invalid')
assert.equal(acceptFormalResponse(null,'S').reason,'invalid')
console.log('ok')
