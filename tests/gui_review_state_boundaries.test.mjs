import assert from 'node:assert/strict'
import {aiDockArrivalMode} from '../viewer/features/ai-review/ai-dock-placement.mjs'
import {createReviewDraftHistory} from '../viewer/services/review-draft-history.mjs'
import {defaultWorkspaceState,restoreWorkspaceState,workspaceMetadata,switchWorkspaceTabToCurrent}
  from '../viewer/state/workspace-layout.mjs'

assert.equal(aiDockArrivalMode({hidden:true,current:'A',received:'A',focusInside:false}),'pending')
assert.equal(aiDockArrivalMode({hidden:false,current:'A',received:'B',focusInside:false}),'pending')
assert.equal(aiDockArrivalMode({hidden:false,current:'A',received:'A',focusInside:true}),'defer')
assert.equal(aiDockArrivalMode({hidden:false,current:'A',received:'A',focusInside:false}),'refresh')

const history=createReviewDraftHistory()
history.seed('A',{decision:'hold',reason:'private'})
history.record('A',{decision:'reject',reason:'changed'})
history.clearAll()
assert.equal(history.move('A',-1),null)

const context={projectId:'P',profileId:'F',snapshotId:'S',instanceId:'I1'}
const raw={...defaultWorkspaceState('P'),context,panes:[{id:'left',activeTab:'R',tabs:[
  {id:'R',snapshotId:'S',profileId:'F',instanceId:'I2',viewState:{anchor:'A'}}]}]}
assert.equal(restoreWorkspaceState(raw,context,['S']).state.panes[0].tabs[0].status,'unavailable')
assert.equal(restoreWorkspaceState(raw,{...context,instanceId:'I2'},['S']).diagnostics[0].code,'instance-mismatch')
assert.equal(workspaceMetadata(raw,{...context,instanceId:'I2'}).status,'unavailable')
assert.equal(switchWorkspaceTabToCurrent({id:'R',status:'unavailable'},context,true).instanceId,'I1')
console.log('GUI review state boundaries: PASS')
