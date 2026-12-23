import assert from 'node:assert/strict'
import * as L from '../viewer/state/workspace-layout.mjs'
import {createWorkspace,maximize,restore,visiblePaneIds,setRelated} from '../viewer/components/multi-pane.mjs'

// docs/77 6.3: rules the spec does not state are 'unknown', never a confirmed value.
for(const w of [1281,1500,1600,1919,1919.5])assert.equal(L.navigatorDefault(w),'unknown',String(w))
for(const w of [0,-1,NaN,Infinity,-Infinity,undefined,null,'1920','1280'])assert.equal(L.navigatorDefault(w),'unknown',String(w))
assert.equal(L.navigatorDefault(1920),'open')
assert.equal(L.navigatorDefault(1280),'collapsed')
assert.equal(L.navigatorDefault(1),'collapsed')

// An unknown default must not be presented as a confirmed layout value.
const mid=L.computeWorkspaceLayout({width:1600,height:900})
assert.equal(mid.status,'ok')
assert.equal(mid.navigatorDefault,'unknown')
assert.equal(L.computeWorkspaceLayout({width:1600,height:900,navigatorCollapsed:true}).navigator,40)
assert.equal(L.computeWorkspaceLayout({width:1600,height:900,navigatorCollapsed:false}).navigator,240)
for(const bad of [{},{width:NaN,height:900},{width:1600,height:-1},{width:'1600',height:900}])
  assert.deepEqual(L.computeWorkspaceLayout(bad),{status:'unknown'})
assert.deepEqual(L.computeWorkspaceLayout(),{status:'unknown'})

for(const h of [0,-5,NaN,Infinity,null,'900']){
  const d=L.drawerHeight(200,h)
  assert.deepEqual([d.status,d.height],['unknown',null],String(h))
  assert.equal(L.bodyHeight(h),null,String(h))
}
assert.equal(L.drawerHeight(NaN,1080).height,120)
assert.equal(L.drawerHeight(undefined,1080).clamped,false)

// Saving: failure is reported, the stored value is untouched, and nothing is invented for an unwritable key.
{
  const store=new Map([['k','45']]), fails=[]
  let broken=true
  const saver=L.createLayoutSaver({setItem:(k,v)=>{if(broken)throw new Error('quota');store.set(k,v)}},f=>fails.push(f),5)
  saver.schedule('k',30);saver.flush()
  assert.equal(store.get('k'),'45')
  assert.equal(fails.length,1)
  assert.equal(saver.pendingCount(),0)
  broken=false;saver.schedule('k',30);saver.flush()
  assert.equal(store.get('k'),'30')
}

// Maximize is a temporary state: the restore ratio is kept and the persisted layout fields stay unchanged.
const base=createWorkspace({context:{snapshotId:'s',profileId:'p'},panes:[{id:'left'},{id:'right'}],ratio:37})
const max=maximize(base,'right')
assert.equal(max.layoutMode,'maximized')
assert.deepEqual(visiblePaneIds(max),['right'])
assert.equal(max.ratio,37)
assert.deepEqual(max.saved,{layoutMode:'two',ratio:37,activePaneId:'left'})
assert.equal(base.layoutMode,'two')
assert.equal(base.saved,null)
const back=restore(max)
assert.equal(back.layoutMode,'two')
assert.equal(back.ratio,37)
assert.equal(back.saved,null)
assert.equal(back.maximizedPaneId,null)
assert.deepEqual(visiblePaneIds(back),['left','right'])
assert.deepEqual(back.panes,base.panes)

// A ratio changed while maximized does not leak into the restored layout.
const drifted={...max,ratio:80}
assert.equal(restore(drifted).ratio,37)
// Repeated maximize keeps the first saved ratio; restore on a non-maximized workspace is a no-op.
assert.equal(maximize(max,'left'),max)
assert.equal(restore(base),base)
// Unknown pane: no state change.
assert.equal(maximize(base,'nope'),base)
// Maximize/restore twice returns to the same ratio.
assert.equal(restore(maximize(restore(max),'left')).ratio,37)
// Related-state edits while maximized survive the restore.
assert.deepEqual(restore(setRelated(max,[{id:1}])).related,[{id:1}])
console.log('workspace layout operations ok')
