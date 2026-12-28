import assert from 'node:assert/strict'
import {defaultWorkspaceState,restoreWorkspaceState,switchWorkspaceTabToCurrent}
  from '../viewer/state/workspace-layout.mjs'

const context={projectId:'P1',profileId:'default',snapshotId:'S2'}
const raw={...defaultWorkspaceState('P1'),context:{...context,snapshotId:'S1'},
  paneRatios:[30,70],navigatorState:{open:false,width:900},drawerState:{open:true,height:900},
  panes:[{id:'left',activeTab:'A1',tabs:[
    {id:'A1',snapshotId:'S1',profileId:'default',viewState:{anchor:'ANC-1',scroll:{top:42,left:5},
      cursor:{line:9,column:2},fold:['BLOCK-1'],search:{active:true,matchIndex:2,query:'secret'}}},
    {id:'A2',snapshotId:'S2',profileId:'other',viewState:{}}]}],
  filters:{rightKind:'rtl',sourceText:'secret'},history:['REQ-1'],updatedAt:'2026-12-22T00:00:00Z'}
const {state,diagnostics}=restoreWorkspaceState(raw,context,['S2'])
assert.deepEqual(state.paneRatios,[30,70])
assert.equal(state.navigatorState.width,360)
assert.equal(state.drawerState.height,480)
assert.deepEqual(state.panes[0].tabs.map(t=>t.status),['unavailable','unavailable'])
assert.deepEqual(state.panes[0].tabs[0].viewState.search,{active:true,matchIndex:2})
assert.equal(JSON.stringify(state).includes('secret'),false)
assert.equal(diagnostics.filter(d=>d.code==='snapshot-unavailable').length,2)
assert.equal(switchWorkspaceTabToCurrent(state.panes[0].tabs[0],context),null)
assert.deepEqual(switchWorkspaceTabToCurrent(state.panes[0].tabs[0],context,true),
  {id:'A1',snapshotId:'S2',profileId:'default',viewState:{},status:'ready'})
assert.equal(restoreWorkspaceState(raw,{...context,projectId:'P2'},['S2']).diagnostics[0].code,'project-mismatch')
assert.equal(restoreWorkspaceState(raw,{...context,profileId:'other'},['S2']).diagnostics[0].code,'profile-mismatch')
assert.deepEqual(restoreWorkspaceState({...raw,paneRatios:[10,10]},context,['S2']).state.paneRatios,[45,55])
console.log('Workspace state restoration: PASS')
