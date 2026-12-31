import assert from 'node:assert/strict'
import * as m from '../viewer/components/multi-pane.mjs'

const t=(artifactId,snapshotId='s1',profileId='p1')=>({artifactId,viewKind:'source',snapshotId,profileId})
const ctx={snapshotId:'s1',profileId:'p1'}
function base(){
  return m.createWorkspace({context:ctx,ratio:40,panes:[
    {id:'L',tabs:[t('spec')],activeTab:m.tabKey(t('spec')),viewState:{scrollTop:10}},
    {id:'R',tabs:[t('rtl'),t('tb')],activeTab:m.tabKey(t('tb')),viewState:{scrollTop:99}}]})
}

// A→B→A must not revive a request issued during the first visit to A.
{
  const initial=m.issueToken(base(),'R','old')
  const response={token:'old',epoch:initial.contextEpoch,...ctx,tabKey:initial.panes[1].activeTab}
  const b=m.applyReveal(initial,'R',t('rtl'),{},{explicit:true}).ws
  const a=m.applyReveal(b,'R',t('tb'),{},{explicit:true}).ws
  assert.equal(m.acceptResponse(a,response).accepted,false)
  const replaced=m.replaceActiveTab(initial,'R',t('other')).ws
  assert.equal(m.acceptResponse(replaced,response).accepted,false)
}

// pin: replacement forbidden, related list still updates
let ws=base()
ws=m.setPinned(ws,'R',m.tabKey(t('tb'))).ws
const rej=m.replaceActiveTab(ws,'R',t('other'))
assert.equal(rej.error,'pinned');assert.equal(rej.ws.panes[1].tabs.length,2)
ws=m.setRelated(ws,[{id:'req-1'}]);assert.deepEqual(ws.related,[{id:'req-1'}])
assert.equal(m.applyReveal(ws,'R',t('other'),{scrollTop:5}).applied,false)
assert.equal(m.applyReveal(ws,'R',t('tb'),{scrollTop:5}).ws.panes[1].viewState.scrollTop,5)
// A user choice can open a separate tab without replacing the pinned one.
const explicit=m.applyReveal(m.setFollow(ws,'R',false),'R',t('other'),{scrollTop:7},{explicit:true})
assert.equal(explicit.applied,true)
assert.ok(explicit.ws.panes[1].tabs.some(tab=>m.tabKey(tab)===m.tabKey(t('tb'))))
assert.ok(explicit.ws.panes[1].pinned.includes(m.tabKey(t('tb'))))
assert.equal(m.applyReveal(ws,'R',t('other','s2'),{scrollTop:7},{explicit:true}).applied,false)
assert.equal(m.replaceActiveTab(base(),'R',t('other')).ws.panes[1].activeTab,m.tabKey(t('other')))
assert.equal(m.setPinned(base(),'R','nope').error,'unknown-tab')

// Follow OFF keeps position and active tab; Follow ON moves
ws=m.setFollow(base(),'R',false)
let r=m.applyReveal(ws,'R',t('rtl'),{scrollTop:1})
assert.equal(r.applied,false);assert.equal(r.ws.panes[1].viewState.scrollTop,99);assert.equal(r.ws.panes[1].activeTab,m.tabKey(t('tb')))
r=m.applyReveal(base(),'R',t('rtl'),{scrollTop:1})
assert.equal(r.applied,true);assert.equal(r.ws.panes[1].viewState.scrollTop,1)

// swap exchanges tabs/viewState, keeps ratio
const sw=m.swap(base())
assert.equal(sw.ratio,40);assert.equal(sw.panes[0].tabs.length,2);assert.equal(sw.panes[0].viewState.scrollTop,99)
assert.equal(sw.panes[1].viewState.scrollTop,10)
assert.deepEqual(m.swap(sw).panes,base().panes)

// maximize / restore
let mx=m.maximize(base(),'R')
assert.deepEqual(m.visiblePaneIds(mx),['R']);assert.equal(mx.saved.ratio,40)
mx=m.scrollPane(mx,'R',123)
const rs=m.restore(mx)
assert.equal(rs.layoutMode,'two');assert.equal(rs.ratio,40);assert.deepEqual(m.visiblePaneIds(rs),['L','R'])
assert.equal(rs.panes[1].viewState.scrollTop,123)
assert.equal(m.restore(base()).layoutMode,'two')
assert.equal(m.maximize(m.maximize(base(),'R'),'L').maximizedPaneId,'R')
assert.equal(m.maximize(base(),'X').layoutMode,'two')
assert.equal(m.swap(m.maximize(base(),'R')).layoutMode,'maximized')

// history: explicit only, dedupe, back/forward restore
ws=m.recordHistory(base(),'explicit')
ws=m.recordHistory(ws,'explicit');assert.equal(ws.history.length,1)
ws=m.recordHistory(m.scrollPane(ws,'R',500),'scroll');assert.equal(ws.history.length,1)
ws=m.recordHistory(ws,'reveal');assert.equal(ws.history.length,1)
ws.selection={id:'req-2'}
ws=m.recordHistory(m.scrollPane(ws,'R',7),'explicit');assert.equal(ws.history.length,2)
let back=m.stepHistory(ws,-1)
assert.equal(back.ws.selection,null);assert.equal(back.ws.panes[1].viewState.scrollTop,99);assert.equal(back.ws.historyIndex,0)
let fwd=m.stepHistory(back.ws,1)
assert.deepEqual(fwd.ws.selection,{id:'req-2'});assert.equal(fwd.ws.panes[1].viewState.scrollTop,7)
assert.equal(m.stepHistory(fwd.ws,1).error,'out-of-range')
assert.equal(m.stepHistory(base(),-1).error,'out-of-range')
// truncation of forward entries after navigating from the middle
let mid=m.scrollPane(back.ws,'L',3);mid=m.recordHistory(mid,'explicit')
assert.equal(mid.history.length,2)

// missing snapshot
const miss=m.stepHistory(ws,-1,()=>false)
assert.equal(miss.missing.reason,'snapshot-missing');assert.equal(miss.missing.action,'open-current')
assert.deepEqual(miss.missing.currentContext,ctx);assert.deepEqual(miss.ws.panes,ws.panes)
assert.equal(miss.ws.historyIndex,ws.historyIndex)
assert.equal(m.stepHistory(miss.ws,-1).ws.historyIndex,ws.historyIndex-1)

// context change: epoch, cancel pending, keep old tabs as stale
ws=m.issueToken(base(),'R','tok1')
assert.equal(m.acceptResponse(ws,{token:'tok1',epoch:0,snapshotId:'s1',profileId:'p1',tabKey:m.tabKey(t('tb'))}).accepted,true)
const ctx2={snapshotId:'s2',profileId:'p1'}
const changed=m.changeContext(ws,ctx2)
assert.equal(changed.contextEpoch,1)
assert.equal(m.acceptResponse(changed,{token:'tok1',epoch:0,snapshotId:'s1',profileId:'p1',tabKey:m.tabKey(t('tb'))}).accepted,false)
assert.equal(changed.panes[1].tabs.length,2);assert.ok(changed.panes[1].tabs.every(tab=>tab.stale))
const again=m.issueToken(changed,'R','tok2')
assert.equal(m.acceptResponse(again,{token:'tok2',epoch:1,snapshotId:'s1',profileId:'p1',tabKey:m.tabKey(t('tb'))}).reason,'context-mismatch')
assert.equal(m.acceptResponse(again,{token:'tok2',epoch:0,snapshotId:'s2',profileId:'p1',tabKey:m.tabKey(t('tb'))}).reason,'epoch-mismatch')
assert.equal(m.acceptResponse(again,{token:'tok2',epoch:1,snapshotId:'s2',profileId:'p1',tabKey:'zzz'}).reason,'tab-mismatch')
// profile difference alone invalidates
const prof=m.changeContext(base(),{snapshotId:'s1',profileId:'p2'})
assert.ok(prof.panes[0].tabs.every(tab=>tab.stale))
// instanceRef distinguishes tabs
assert.notEqual(m.tabKey({...t('a'),instanceRef:'i1'}),m.tabKey(t('a')))
// Invalid identities must never become a key containing the string "undefined".
for(const invalid of [null,{}, {...t('a'),snapshotId:''},{...t('a'),instanceRef:42}]){
  assert.throws(()=>m.tabKey(invalid),/invalid-tab-key/)
  assert.equal(m.replaceActiveTab(base(),'R',invalid).error,'invalid-tab-key')
  assert.equal(m.applyReveal(base(),'R',invalid,{}).reason,'invalid-tab-key')
}
// A token cannot be reassigned to another pane or inherited from Object.prototype.
const tokenWs=m.issueToken(base(),'R','__proto__')
assert.equal(m.issueToken(tokenWs,'L','__proto__'),tokenWs)
assert.equal(m.acceptResponse(base(),{token:'constructor'}).reason,'unknown-or-cancelled-token')
assert.equal(m.acceptResponse(tokenWs,{token:'__proto__',epoch:0,snapshotId:'s1',profileId:'p1',
  tabKey:m.tabKey(t('tb'))}).accepted,true)
// out-of-order responses: only the latest token is accepted
ws=base()
for(let i=0;i<100;i++)ws=m.issueToken(ws,'R','t'+i)
assert.equal(m.acceptResponse(ws,{token:'t5',epoch:0,snapshotId:'s1',profileId:'p1',tabKey:m.tabKey(t('tb'))}).accepted,false)
assert.equal(m.acceptResponse(ws,{token:'t99',epoch:0,snapshotId:'s1',profileId:'p1',tabKey:m.tabKey(t('tb'))}).accepted,true)
assert.notEqual(m.tabKey({...t('a|b'),viewKind:'c'}),m.tabKey({...t('a'),viewKind:'b|c'}))
assert.equal(m.acceptResponse(m.replaceActiveTab(ws,'R',t('new')).ws,
  {token:'t99',epoch:0,snapshotId:'s1',profileId:'p1',tabKey:m.tabKey(t('tb'))}).reason,'unknown-or-cancelled-token')
// three-pane fallback keeps hidden pane tabs, pins and viewState
{
  let w=m.createWorkspace({context:ctx,panes:[
    {id:'L',tabs:[t('spec')],activeTab:m.tabKey(t('spec')),viewState:{scrollTop:10}},
    {id:'R',tabs:[t('rtl')],activeTab:m.tabKey(t('rtl')),viewState:{scrollTop:20}},
    {id:'P',tabs:[t('pat'),t('pat2')],activeTab:m.tabKey(t('pat2')),viewState:{scrollTop:30}}]})
  w=m.setPinned(w,'P',m.tabKey(t('pat'))).ws
  const wide=m.applyLayout(w,m.resolveLayout(2066))
  assert.equal(wide.ws.layoutMode,'three')
  const narrow=m.applyLayout(wide.ws,m.resolveLayout(1125))
  assert.equal(narrow.ws.layoutMode,'two')
  assert.deepEqual(m.visiblePaneIds(narrow.ws),['L','R'])
  assert.deepEqual(narrow.ws.panes,w.panes)
  const scrolled=m.scrollPane(narrow.ws,'P',77)
  const back=m.applyLayout(scrolled,m.resolveLayout(2066)).ws
  assert.equal(back.layoutMode,'three');assert.equal(back.panes[2].viewState.scrollTop,77)
  assert.equal(back.panes[2].tabs.length,2);assert.deepEqual(back.panes[2].pinned,[m.tabKey(t('pat'))])
  assert.equal(back.panes[2].activeTab,m.tabKey(t('pat2')))
}

// undecided items are 'unknown', never a confirmed layout
assert.equal(m.resolveLayout(2066,4).status,'unknown');assert.equal(m.resolveLayout(2066,4).reason,'four-pane-undecided')
assert.equal(m.resolveLayout(2066,4).mode,null)
for(const bad of [NaN,undefined,'1200',Infinity]){const l=m.resolveLayout(bad);assert.equal(l.status,'unknown');assert.equal(l.mode,null)}
assert.equal(m.resolveLayout(1125).status,'fallback');assert.equal(m.resolveLayout(1125).mode,'two')
assert.equal(m.resolveLayout(1126).status,'decided')
assert.equal(m.applyLayout(base(),m.resolveLayout(NaN)).error,'layout-unknown')
assert.equal(m.applyLayout(m.maximize(base(),'R'),m.resolveLayout(2066)).error,'maximized')
console.log('multi-pane state: ok')

{
  let w=m.recordHistory(base(),'explicit')
  const scrolled=m.scrollPane(w,'L',123)
  assert.equal(scrolled.history,w.history)
  assert.notEqual(scrolled.panes[0].viewState,w.panes[0].viewState)
  assert.notEqual(w.panes[0].viewState.scrollTop,123)
  w=m.issueToken({...base(),context:{...ctx,projectId:'project',instanceRef:'top.fifo'}},'R','scoped')
  const response={token:'scoped',epoch:w.contextEpoch,snapshotId:ctx.snapshotId,profileId:ctx.profileId,tabKey:w.panes[1].activeTab}
  assert.equal(m.acceptResponse(w,response).accepted,false)
  assert.equal(m.acceptResponse(w,{...response,projectId:'project',instanceRef:'top.fifo'}).accepted,true)
}

assert.equal(m.restore(m.maximize(base(),'R')).activePaneId,base().activePaneId)

{
  const ws=m.setRelated({...base(),selection:{id:'old'}},[{id:'old'}])
  const next=m.changeContext(ws,{snapshotId:'new',profileId:'p'})
  assert.equal(next.selection,null);assert.deepEqual(next.related,[])
  assert.equal(ws.selection.id,'old')
}
