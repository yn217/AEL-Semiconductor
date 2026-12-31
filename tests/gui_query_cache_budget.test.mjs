import test from 'node:test'
import assert from 'node:assert/strict'
import {createSelectionContext} from '../viewer/state/selection-context.mjs'

test('query cache is byte bounded, scoped and cleared on permission changes',()=>{
  const state=createSelectionContext({project:'P',profile:'F',permissionRevision:'r1'},
    {cacheMaxBytes:900,cacheEntryBytes:600})
  const save=(target,data)=>state.finish(state.begin('lane',{target,scope:'read'}),'ok',data)
  save('A',{text:'a'.repeat(120)})
  assert.equal(state.cacheStats().entries,1)
  save('B',{text:'b'.repeat(120)})
  assert.ok(state.cacheStats().bytes<=900)
  assert.equal(state.cacheStats().entries,1)
  save('B',{text:'x'.repeat(1000)})
  assert.equal(state.cacheStats().entries,0)
  const cyclic={};cyclic.self=cyclic
  save('C',cyclic)
  assert.equal(state.cacheStats().bytes,0)
  save('D',{text:'safe'})
  state.revoke('read')
  assert.equal(state.cacheStats().entries,0)
  assert.throws(()=>state.begin('lane',{scope:'read'}),/permission revoked/)
  state.authorize('read');save('D',{text:'safe'})
  state.context({project:'P',profile:'F',permissionRevision:'r2'})
  assert.equal(state.cacheStats().bytes,0)
})

test('equivalent range keys share cache and invalid ranges preserve live requests',()=>{
  const state=createSelectionContext({project:'P',profile:'F'})
  const ticket=state.begin('lane',{scope:'read',range:{last:8,first:2}})
  assert.throws(()=>state.begin('lane',{range:{bad:undefined}}),/Invalid query range/)
  assert.equal(state.accepts(ticket),true)
  state.finish(ticket,'ok',['result'])
  state.begin('lane',{scope:'read',range:{first:2,last:8}})
  assert.deepEqual(state.view('lane').data,['result'])
})

test('cache never reuses a different target revision or pane anchor',()=>{
  const state=createSelectionContext({project:'P',profile:'F',snapshotId:'S'})
  state.select('Requirement','A',{revisionId:'R1',scope:{section:'one'}})
  state.finish(state.begin('source',{scope:'read'}),'ok','old')
  state.select('Requirement','A',{revisionId:'R2',scope:{section:'one'}})
  state.begin('source',{scope:'read'})
  assert.equal(state.view('source').data,undefined)
  state.pane('rtl','Artifact','RTL',{line:1})
  state.finish(state.begin('pane',{pane:'rtl',scope:'read'}),'ok','line one')
  state.pane('rtl','Artifact','RTL',{line:20})
  state.begin('pane',{pane:'rtl',scope:'read'})
  assert.equal(state.view('pane').data,undefined)
})
