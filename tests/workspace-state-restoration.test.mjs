import assert from 'node:assert/strict'
import {defaultWorkspaceState,restoreWorkspaceState,switchWorkspaceTabToCurrent,sourceTabViewState,sourceTabPosition,workspacePinnedId,workspacePaneFocus}
  from '../viewer/state/workspace-layout.mjs'

const context={projectId:'P1',profileId:'default',snapshotId:'S2'}
assert.deepEqual(restoreWorkspaceState({...defaultWorkspaceState('P1'),context,
  paneFocus:{pane:'rtl',id:'rtl-search'}},context,['S2']).state.paneFocus,{pane:'rtl',id:'rtl-search'})
assert.equal(workspacePaneFocus({pane:'rtl',id:'<script>'}),null)
assert.equal(workspacePaneFocus({pane:'unknown',id:'rtl-search'}),null)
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
// A partially clipped source row has a negative offset. Preserve it through
// the same serialization and validation path used by the workbench.
const position={line:120,scroll:[42,-7.5]}
const tabView=sourceTabViewState(position.line,position.scroll)
const saved=restoreWorkspaceState({...defaultWorkspaceState('P1'),context,
  panes:[{id:'left',activeTab:'A1',tabs:[{id:'A1',snapshotId:'S2',viewState:tabView}]}]},context,['S2'])
assert.deepEqual(sourceTabPosition(saved.state.panes[0].tabs[0].viewState),position)
assert.deepEqual(sourceTabPosition({cursor:{line:3},scroll:{left:2,top:11}}),{line:3,scroll:[2,11]})
assert.deepEqual(sourceTabPosition({cursor:{line:0},rowOffset:5}),{line:null,scroll:null})
// Navigation can change the selection while the comparison remains pinned.
const pinnedState=restoreWorkspaceState({...defaultWorkspaceState('P1'),context,
  filters:{selectionId:'REQ-NEW',pinned:true,pinnedId:'REQ-PIN'}},context,['S2']).state
assert.equal(workspacePinnedId(pinnedState.filters),'REQ-PIN')
assert.equal(workspacePinnedId({pinned:true,selectionId:'REQ-OLD'}),'REQ-OLD')
assert.equal(workspacePinnedId({pinned:true,selectionId:'REQ-NEW',pinnedId:'invalid id'}),null)
assert.equal(workspacePinnedId({pinned:false,pinnedId:'REQ-PIN'}),null)
console.log('Workspace state restoration: PASS')
