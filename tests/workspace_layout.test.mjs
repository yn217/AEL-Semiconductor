import assert from 'node:assert/strict'
import * as L from '../viewer/state/workspace-layout.mjs'
{
  const context={projectId:'P1',profileId:'default',snapshotId:'abc123'}
  const input={formatVersion:1,projectId:'P1',context,paneRatios:[30,70],
    panes:[{artifactId:'SPEC-1',viewState:{scrollTop:12},sourceText:'secret'},{artifactId:'RTL-1'}],
    selectionId:'REQ-1',layoutMode:'stacked'}
  const result=L.workspaceMetadata(input,context)
  // Existing comparison modes must survive a workspace save and reload.
  for(const rightKind of ['rtl','spec','pattern','sva','log','test','evidence','impact']){
    const saved=L.workspaceMetadata({...input,rightKind},context)
    const restored=L.readWorkspaceMetadata({getItem:()=>JSON.stringify(saved.state)},context)
    assert.equal(restored.state.rightKind,rightKind)
  }
  assert.equal(L.workspaceMetadata({...input,rightKind:'unknown'},context).state.rightKind,'rtl')
  assert.equal(result.status,'ok')
  assert.equal(JSON.stringify(result.state).includes('secret'),false)
  assert.equal(L.workspaceMetadata(input,{...context,projectId:'P2'}).status,'foreign')
  assert.equal(L.workspaceMetadata(input,{...context,snapshotId:'old'}).status,'unavailable')
  assert.equal(L.workspaceMetadata({...input,paneRatios:[90,70]},context).status,'invalid')
  const storage={getItem:()=>JSON.stringify(result.state)}
  assert.equal(L.readWorkspaceMetadata(storage,context).state.paneRatios[0],30)
}
const D=L.DIMENSIONS
assert.equal(L.chromeHeight(),236)
assert.deepEqual([D.app,D.context,D.compareToolbar,D.paneTabs,D.location,D.trace,D.status],[44,36,36,34,28,32,26])
assert.equal(L.navigatorWidth(undefined,false),240)
assert.equal(L.navigatorWidth(100,false),180)
assert.equal(L.navigatorWidth(999,false),360)
assert.equal(L.navigatorWidth(300,true),40)
assert.equal(L.navigatorDefault(1920),'open')
assert.equal(L.navigatorDefault(1280),'collapsed')
assert.equal(L.navigatorDefault(1600),'unknown')
assert.equal(L.navigatorDefault(NaN),'unknown')
assert.equal(L.drawerHeight(50,1080).height,120)
assert.equal(L.drawerHeight(900,1080).height,480)
assert.equal(L.drawerHeight(480,720).height,244)
assert.equal(L.drawerHeight(480,720).clamped,true)
assert.equal(L.drawerHeight(200,500).status,'unavailable')
assert.equal(L.drawerHeight(200,undefined).status,'unknown')
const s=L.splitPaneWidths(1920-240)
assert.equal(s.left+s.right,1672)
assert.ok(Math.abs(s.left/1672-0.45)<1e-9)
assert.equal(L.splitPaneWidths(727),null)
assert.deepEqual(L.splitPaneWidths(728),{left:360,right:360})
assert.equal(L.splitPaneWidths(728,10).left,360)
let l=L.computeWorkspaceLayout({width:1920,height:1080})
assert.equal(l.navigator,240);assert.equal(l.mode,'split');assert.equal(l.body,844)
l=L.computeWorkspaceLayout({width:1280,height:720})
assert.equal(l.navigator,40);assert.equal(l.mode,'split')
l=L.computeWorkspaceLayout({width:900,height:720,navigatorCollapsed:false})
assert.equal(l.mode,'single')
assert.equal(L.computeWorkspaceLayout({width:0,height:720}).status,'unknown')
const st={activePane:'left',tabs:['a','b'],pos:7}
const sw=L.switchSinglePane(st,'right')
assert.deepEqual({...sw,activePane:'left'},st)
assert.equal(L.switchSinglePane(st,'x'),st)
console.log('workspace layout ok')

assert.deepEqual(L.recentWorkspaceHistory(['REQ-A','REQ-B'],['REQ-C','REQ-A'],'REQ-B',3),
  ['REQ-C','REQ-A','REQ-B'])
assert.deepEqual(L.recentWorkspaceHistory(['REQ-A'],['invalid id','REQ-B'],'REQ-C',2),['REQ-B','REQ-C'])
