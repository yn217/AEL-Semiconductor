import assert from 'node:assert/strict'
import {createWorkspaceManifest,readWorkspaceManifest} from '../viewer/state/workspace-session.mjs'
const context={project:'P',profile:'F',snapshot:'S',instance:null}
const positions={spec:{art:'SPEC-1',hash:'a'.repeat(64),line:12,x:0,offset:3},bad:{art:'secret'}}
const manifest=createWorkspaceManifest(context,'REQ-1',positions)
assert.equal(manifest.target,'REQ-1')
assert.deepEqual(Object.keys(manifest.positions),['spec'])
assert.equal(readWorkspaceManifest(manifest,context).ok,true)
assert.equal(readWorkspaceManifest(manifest,{...context,snapshot:'S2'}).reason,'context-changed')
assert.equal(readWorkspaceManifest({...manifest,schema:99},context).reason,'unsupported-schema')
assert.equal(createWorkspaceManifest(context,'secret text',{}).target,null)

assert.equal(readWorkspaceManifest({schema:1,positions:{}},{}).reason,'invalid-manifest')
assert.equal(readWorkspaceManifest({...manifest,positions:[]},context).reason,'invalid-manifest')
assert.equal(readWorkspaceManifest({...manifest,context:{...context,instance:'other'}},context).reason,'context-changed')
assert.throws(()=>createWorkspaceManifest({},'REQ-1',{}))
const bounded=createWorkspaceManifest(context,'REQ-1',{
  spec:{...positions.spec,x:-1},rtl:{...positions.spec,offset:1e9},
  verification:{...positions.spec,line:1e10}
})
assert.deepEqual(bounded.positions,{})
