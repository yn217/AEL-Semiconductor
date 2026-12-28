import test from 'node:test'
import assert from 'node:assert/strict'
import {applyLayout,graphEdges,graphPositions,semanticDigest,semanticEdit,tableRow,requestDelete} from '../viewer/features/operation-combination/fsm-editor.mjs'
import {resultAfterFailure} from '../viewer/features/contracts/fsm-contract.mjs'

const fsm={id:'F',states:[{id:'A',initial:true,anchors:['SA']},{id:'B'}],transitions:[
  {id:'T',from:'A',to:'B',event:'start',guard:'go',anchors:['TA']},
  {id:'L',from:'B',to:'B',guard:'busy'}]}
const layout={fsmRef:'F',layoutRevision:1,nodePositions:{A:{x:0,y:0},B:{x:200,y:0}},
  edgeRoutes:{},viewport:{x:0,y:0,zoom:1}}

test('routes and viewport change display geometry without changing semantics',()=>{
  const digest=semanticDigest(fsm)
  const changed=applyLayout(layout,{type:'route',id:'T',points:[[100,80]]})
  const edge=graphEdges(fsm,graphPositions(fsm,changed),changed).find(e=>e.id==='T')
  assert.match(edge.path,/100 80/)
  assert.equal(changed.layoutRevision,2)
  assert.deepEqual(layout.edgeRoutes,{})
  assert.equal(semanticDigest(fsm),digest)
  assert.throws(()=>applyLayout(layout,{type:'move',id:'A',x:NaN,y:0}))
  assert.throws(()=>applyLayout(layout,{type:'route',id:'T',points:[[0,Infinity]]}))
})

test('semantic edits preserve IDs and reject invalid endpoints',()=>{
  assert.equal(semanticEdit('draft',fsm,{id:'T',patch:{id:'X'}}).ok,false)
  assert.equal(semanticEdit('draft',fsm,{id:'T',patch:{to:'missing'}}).ok,false)
  const edited=semanticEdit('draft',fsm,{id:'T',patch:{event:'reset',guard:''}})
  assert.equal(edited.fsm.transitions[0].guard,null)
  assert.notEqual(semanticDigest(edited.fsm),semanticDigest(fsm))
  assert.equal(fsm.transitions[0].guard,'go')
  assert.equal(tableRow(fsm,{kind:'wrong',id:'A'}),null)
  assert.equal(requestDelete('draft',fsm,{kind:'state',id:'missing'}).ok,false)
  assert.deepEqual(requestDelete('draft',fsm,{kind:'state',id:'A'}).impact.anchors,['SA','TA'])
})

test('failed reload cannot retain another profile',()=>{
  const previous={snapshotId:'S',profileId:'P'}
  assert.equal(resultAfterFailure(previous,'S','P'),previous)
  assert.equal(resultAfterFailure(previous,'S','Q'),null)
  assert.equal(resultAfterFailure(previous,'T','P'),null)
})
