import assert from 'node:assert/strict'
import {engineeringWorkspaces,workspaceActionState} from '../viewer/components/engineering-workspaces.mjs'

assert.deepEqual(engineeringWorkspaces.map(w=>w.issue),Array.from({length:8},(_,i)=>657+i))
for(const workspace of engineeringWorkspaces){
  assert.ok(workspace.actions.length)
  for(const [label,action] of workspace.actions){
    assert.ok(label&&action)
    const state=workspaceActionState(action,()=>null)
    assert.equal(state.available,state.kind==='pane')
  }
}
assert.equal(workspaceActionState('tool',()=>({disabled:false,hidden:false})).available,true)
assert.equal(workspaceActionState('tool',()=>({disabled:true})).available,false)
assert.equal(workspaceActionState('tool',()=>({hidden:true})).available,false)
