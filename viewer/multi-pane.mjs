// Pure state transitions for docs/70 §6.3. Every function returns a new workspace and never mutates its input.
const clone=value=>structuredClone(value)

export function tabKey(tab){
  const base=[tab.artifactId,tab.viewKind,tab.snapshotId,tab.profileId]
  if(tab.instanceRef)base.push(tab.instanceRef)
  return base.join('|')
}

export function createWorkspace({context,panes,ratio=45}){
  return {context:clone(context),contextEpoch:0,panes:clone(panes).map(pane=>({
    id:pane.id,tabs:pane.tabs||[],activeTab:pane.activeTab??null,followMode:pane.followMode||'on',
    pinned:pane.pinned||[],viewState:pane.viewState||{scrollTop:0}})),
    activePaneId:panes[0]?.id??null,layoutMode:'two',saved:null,maximizedPaneId:null,ratio,
    selection:null,related:[],history:[],historyIndex:-1,pending:{}}
}

const pane=(ws,id)=>ws.panes.find(item=>item.id===id)

export function setPinned(ws,paneId,key,pinned=true){
  const next=clone(ws), target=pane(next,paneId)
  if(!target||!target.tabs.some(tab=>tabKey(tab)===key))return {ws,error:'unknown-tab'}
  target.pinned=target.pinned.filter(item=>item!==key)
  if(pinned)target.pinned.push(key)
  return {ws:next}
}

export function replaceActiveTab(ws,paneId,tab){
  const next=clone(ws), target=pane(next,paneId)
  if(!target)return {ws,error:'unknown-pane'}
  if(target.activeTab!==null&&target.pinned.includes(target.activeTab))return {ws,error:'pinned'}
  const key=tabKey(tab), index=target.tabs.findIndex(item=>tabKey(item)===target.activeTab)
  if(index>=0&&!target.tabs.some(item=>tabKey(item)===key))target.tabs[index]=tab
  else if(!target.tabs.some(item=>tabKey(item)===key))target.tabs.push(tab)
  target.activeTab=key
  return {ws:next}
}

export function setRelated(ws,related){const next=clone(ws);next.related=clone(related);return next}

export function setFollow(ws,paneId,on){
  const next=clone(ws), target=pane(next,paneId)
  if(target)target.followMode=on?'on':'off'
  return next
}

// A reveal is programmatic: it moves follow-on panes only and never records history.
export function applyReveal(ws,paneId,tab,viewState){
  const target=pane(ws,paneId)
  if(!target||target.followMode==='off'||target.pinned.includes(target.activeTab))return {ws,applied:false}
  const next=clone(ws), copy=pane(next,paneId), key=tabKey(tab)
  if(!copy.tabs.some(item=>tabKey(item)===key))copy.tabs.push(tab)
  copy.activeTab=key
  copy.viewState={...copy.viewState,...viewState}
  return {ws:next,applied:true}
}

export function scrollPane(ws,paneId,scrollTop){
  const next=clone(ws), target=pane(next,paneId)
  if(target)target.viewState.scrollTop=scrollTop
  return next
}

export function swap(ws){
  if(ws.layoutMode==='maximized'||ws.panes.length<2)return ws
  const next=clone(ws), [a,b]=next.panes
  for(const field of ['tabs','activeTab','pinned','viewState']){const hold=a[field];a[field]=b[field];b[field]=hold}
  return next
}

export function maximize(ws,paneId){
  if(ws.layoutMode==='maximized'||!pane(ws,paneId))return ws
  const next=clone(ws)
  next.saved={layoutMode:ws.layoutMode,ratio:ws.ratio,activePaneId:ws.activePaneId}
  next.layoutMode='maximized';next.maximizedPaneId=paneId;next.activePaneId=paneId
  return next
}

export function restore(ws){
  if(ws.layoutMode!=='maximized'||!ws.saved)return ws
  const next=clone(ws)
  next.layoutMode=ws.saved.layoutMode;next.ratio=ws.saved.ratio
  next.maximizedPaneId=null;next.saved=null
  return next
}

export function visiblePaneIds(ws){
  return ws.layoutMode==='maximized'?[ws.maximizedPaneId]:ws.panes.map(item=>item.id)
}

function snapshot(ws){
  return clone({context:ws.context,selection:ws.selection,activePaneId:ws.activePaneId,
    panes:ws.panes.map(({id,tabs,activeTab,pinned,viewState,followMode})=>({id,tabs,activeTab,pinned,viewState,followMode}))})
}

// Only explicit navigation is recorded; reveal and scroll never are. Identical consecutive states collapse.
export function recordHistory(ws,cause){
  if(cause!=='explicit')return ws
  const next=clone(ws), entry=snapshot(ws)
  const current=next.history[next.historyIndex]
  if(current&&JSON.stringify(current)===JSON.stringify(entry))return next
  next.history=next.history.slice(0,next.historyIndex+1).concat([entry])
  next.historyIndex=next.history.length-1
  return next
}

// available(context) tells whether the snapshot of a history entry can still be read.
export function stepHistory(ws,delta,available=()=>true){
  const index=ws.historyIndex+delta
  if(index<0||index>=ws.history.length)return {ws,error:'out-of-range'}
  const next=clone(ws), entry=clone(ws.history[index])
  next.historyIndex=index
  if(!available(entry.context)){
    return {ws:next,missing:{reason:'snapshot-missing',snapshotId:entry.context?.snapshotId??null,
      action:'open-current',currentContext:clone(ws.context)}}
  }
  next.context=entry.context;next.selection=entry.selection;next.activePaneId=entry.activePaneId
  next.panes=entry.panes
  if(next.layoutMode==='maximized'){next.layoutMode=ws.saved?.layoutMode||'two';next.maximizedPaneId=null;next.saved=null}
  return {ws:next}
}

export function issueToken(ws,paneId,token){
  const next=clone(ws)
  next.pending[token]={paneId,epoch:ws.contextEpoch,context:clone(ws.context)}
  return next
}

export function changeContext(ws,context){
  const next=clone(ws)
  next.contextEpoch=ws.contextEpoch+1
  next.context=clone(context)
  next.pending={}
  for(const target of next.panes){
    target.tabs=target.tabs.map(tab=>tab.snapshotId===context.snapshotId&&tab.profileId===context.profileId?tab:{...tab,stale:true})
  }
  return next
}

export function acceptResponse(ws,response){
  const request=ws.pending[response.token]
  if(!request)return {accepted:false,reason:'unknown-or-cancelled-token'}
  if(request.epoch!==ws.contextEpoch||response.epoch!==ws.contextEpoch)return {accepted:false,reason:'epoch-mismatch'}
  if(response.snapshotId!==ws.context.snapshotId||response.profileId!==ws.context.profileId)return {accepted:false,reason:'context-mismatch'}
  const target=pane(ws,request.paneId)
  if(!target||!target.tabs.some(tab=>tabKey(tab)===response.tabKey))return {accepted:false,reason:'tab-mismatch'}
  return {accepted:true,paneId:request.paneId}
}
