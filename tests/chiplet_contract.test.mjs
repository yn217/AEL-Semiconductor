import assert from 'node:assert/strict'
import * as c from '../viewer/features/contracts/chiplet-contract.mjs'
const U=c.UNKNOWN
const link={id:'L1',endpoints:[{dieId:'D1',width:16,payloadFormat:'flit',creditUnit:4},{dieId:'D2',width:16,payloadFormat:'flit',creditUnit:8}],
  lanes:[{id:'l0',width:8,status:'ok'},{id:'l1',width:8,status:'failed'}],trainingState:'RETRAIN'}
let t=c.buildDieTree([{id:'A'},{id:'B',parentId:'A'},{id:'C',parentId:'X'},{id:'A'}])
assert.equal(t.roots.length,2);assert.equal(t.roots[0].children[0].id,'B');assert.equal(t.problems.length,2)
t=c.buildDieTree([{id:'A',parentId:'B'},{id:'B',parentId:'A'}]);assert.ok(t.problems.some(p=>p.problem==='parent cycle'))
const e=c.compareEndpoints(link),by=Object.fromEntries(e.rows.map(r=>[r.field,r.result]))
assert.equal(by.width,'match');assert.equal(by.creditUnit,'mismatch');assert.equal(by.clockRelation,U)
assert.equal(c.compareEndpoints({id:'x',endpoints:[{}]}).complete,false)
assert.equal(c.compareEndpoints({id:'z',endpoints:[{width:0},{width:0}]}).rows[0].result,'match')
assert.equal(c.linkState(link,[]).acceptAllowed,U)
assert.equal(c.linkState({...link,active:true},[{state:'RETRAIN',acceptAllowed:false}]).acceptAllowed,false)
assert.equal(c.linkState(link,[{state:'RETRAIN'}]).acceptAllowed,U)
const lt=c.laneTable(link);assert.equal(lt.totalWidth,16);assert.equal(lt.degraded,true)
assert.equal(c.laneTable({id:'n',lanes:[{id:'a'}]}).totalWidth,U)
assert.equal(c.laneTable({id:'n',lanes:[{id:'a'}]}).degraded,U)
const lg=c.compareLogs([{id:1,value:'a'},{id:2,value:'b'}],[{id:1,value:'a'},{id:3,value:'c'}]).map(r=>r.result)
assert.deepEqual(lg,['match','missing-right','missing-left'])
assert.equal(c.pinCheck({snapshot:'s2',profile:'p'},{snapshot:'s1',profile:'p'}).stale,true)
assert.equal(c.pinCheck({snapshot:'s1',profile:'p2'},{snapshot:'s1',profile:'p'}).stale,true)
assert.equal(c.pinCheck({},{snapshot:'s1',profile:'p'}).stale,true)
assert.equal(c.pinCheck({snapshot:'s1',profile:'p'},{snapshot:'s1',profile:'p'}).stale,false)
assert.equal(c.currentEvidence([{snapshot:'s0',profile:'p'}],{snapshot:'s1',profile:'p'})[0].current,false)
assert.equal(c.buildChipletView(null,{snapshot:'s',profile:'p'}).pin.stale,true)
const av=c.buildChipletView({snapshot:'s',profile:'p',links:[{id:'L1',sourceAnchorRefs:['A1'],rtlAnchorRefs:['R1']},{id:'L2',sourceAnchorRefs:[]}]},{snapshot:'s',profile:'p'}).links
assert.deepEqual(av[0].sourceAnchorRefs,['A1']);assert.deepEqual(av[0].rtlAnchorRefs,['R1'])
assert.equal(av[1].sourceAnchorRefs,U);assert.equal(av[1].rtlAnchorRefs,U)
console.log('chiplet_contract ok')
