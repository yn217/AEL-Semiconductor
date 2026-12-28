import assert from 'node:assert/strict'
import * as c from '../viewer/features/contracts/chiplet-contract.mjs'
// Judgement (endpoint match, accept permission, lane totals, log pairing) moved to Core chiplet_view.py and is
// tested in tests/test_chiplet_contract_api.py; the viewer must not export judging functions.
for(const name of ['compareEndpoints','linkState','laneTable','compareLogs'])assert.equal(c[name],undefined,name)
let t=c.buildDieTree([{id:'A'},{id:'B',parentId:'A'},{id:'C',parentId:'X'},{id:'A'}])
assert.equal(t.roots.length,2);assert.equal(t.roots[0].children[0].id,'B');assert.equal(t.problems.length,2)
t=c.buildDieTree([{id:'A',parentId:'B'},{id:'B',parentId:'A'}]);assert.ok(t.problems.some(p=>p.problem==='parent cycle'))
assert.equal(c.pinCheck({snapshot:'s2',profile:'p'},{snapshot:'s1',profile:'p'}).stale,true)
assert.equal(c.pinCheck({snapshot:'s1',profile:'p2'},{snapshot:'s1',profile:'p'}).stale,true)
assert.equal(c.pinCheck({},{snapshot:'s1',profile:'p'}).stale,true)
assert.equal(c.pinCheck({snapshot:'s1',profile:'p'},{snapshot:'s1',profile:'p'}).stale,false)
assert.equal(c.currentEvidence([{snapshot:'s0',profile:'p'}],{snapshot:'s1',profile:'p'})[0].current,false)
assert.equal(c.buildChipletView(null,{snapshot:'s',profile:'p'}).pin.stale,true)
const U=c.UNKNOWN
const core={id:'L',contract:{rows:[]},state:{acceptAllowed:'unknown'},lanes:{degraded:'unknown'}}
const v=c.buildChipletView({snapshot:'s',profile:'p',links:[core],logs:[{id:1,result:'match'}]},{snapshot:'s',profile:'p'})
assert.equal(v.links[0].state.acceptAllowed,'unknown');assert.equal(v.links[0].lanes.degraded,'unknown');assert.equal(v.logs[0].result,'match')
const av=c.buildChipletView({snapshot:'s',profile:'p',links:[{id:'L1',sourceAnchorRefs:['A1'],rtlAnchorRefs:['R1']},{id:'L2',sourceAnchorRefs:[]}]},{snapshot:'s',profile:'p'}).links
assert.deepEqual(av[0].sourceAnchorRefs,['A1']);assert.deepEqual(av[0].rtlAnchorRefs,['R1'])
assert.equal(av[1].sourceAnchorRefs,U);assert.equal(av[1].rtlAnchorRefs,U)
assert.equal(c.shownValue(0),'0');assert.equal(c.shownValue(false),'false');assert.equal(c.shownValue(undefined),U);assert.equal(c.shownValue(null),U)
assert.equal(c.shownValue({a:1}),'{"a":1}')
assert.deepEqual(c.logPair({id:1,left:{value:0},right:{value:''}}),{left:'0',right:''})
assert.deepEqual(c.logPair({id:2,left:{value:'b'},right:null}),{left:'b',right:U})
const dt=c.buildDieTree([{id:'A'},{id:'B',parentId:'A'},{id:'C',parentId:'B'}])
assert.deepEqual(c.dieDepths(dt.roots),[{id:'A',depth:0},{id:'B',depth:1},{id:'C',depth:2}])
assert.deepEqual(c.dieDepths(c.buildDieTree([{id:'A',parentId:'Z'}]).roots),[{id:'A',depth:0}])
console.log('chiplet_contract ok')
