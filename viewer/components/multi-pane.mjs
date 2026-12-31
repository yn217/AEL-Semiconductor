// Pure state transitions for docs/70 §6.3. Every function returns a new workspace and never mutates its input.
const clone=value=>structuredClone(value)

export function tabKey(tab){
  if(!tab||['artifactId','viewKind','snapshotId','profileId'].some(field=>
    typeof tab[field]!=='string'||!tab[field])||
    (tab.instanceRef!=null&&(typeof tab.instanceRef!=='string'||!tab.instanceRef)))
    throw new TypeError('invalid-tab-key')
  const base=[tab.artifactId,tab.viewKind,tab.snapshotId,tab.profileId]
  if(tab.instanceRef)base.push(tab.instanceRef)
  return base.map(value=>encodeURIComponent(value)).join('|')
}

export function createWorkspace({context,panes,ratio=45}){
  return {context:clone(context),contextEpoch:0,panes:clone(panes).map(pane=>({
    id:pane.id,tabs:pane.tabs||[],activeTab:pane.activeTab??null,followMode:pane.followMode||'on',
    pinned:pane.pinned||[],viewState:pane.viewState||{scrollTop:0}})),
    activePaneId:panes[0]?.id??null,layoutMode:'two',saved:null,maximizedPaneId:null,ratio,
    selection:null,related:[],history:[],historyIndex:-1,pending:{}}
}

const pane=(ws,id)=>ws.panes.find(item=>item.id===id)

function invalidatePaneRequests(ws,paneId){
  for(const [token,request] of Object.entries(ws.pending))
    if(request.paneId===paneId)delete ws.pending[token]
}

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
  let key
  try{key=tabKey(tab)}catch{return {ws,error:'invalid-tab-key'}}
  if(target.activeTab!==key)invalidatePaneRequests(next,paneId)
  const index=target.tabs.findIndex(item=>tabKey(item)===target.activeTab)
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

// Automatic reveals respect Follow and pin. An explicit choice can open another
// tab while retaining the pinned tab. History is recorded by the navigation caller.
export function applyReveal(ws,paneId,tab,viewState,{explicit=false}={}){
  const target=pane(ws,paneId)
  if(!target||(!explicit&&target.followMode==='off'))return {ws,applied:false}
  let key
  try{key=tabKey(tab)}catch{return {ws,applied:false,reason:'invalid-tab-key'}}
  if(!explicit&&target.pinned.includes(target.activeTab)&&target.activeTab!==key)return {ws,applied:false}
  if(tab.snapshotId!==ws.context.snapshotId||tab.profileId!==ws.context.profileId)return {ws,applied:false}
  const next=clone(ws), copy=pane(next,paneId)
  if(copy.activeTab!==key)invalidatePaneRequests(next,paneId)
  if(!copy.tabs.some(item=>tabKey(item)===key))copy.tabs.push(tab)
  copy.activeTab=key
  copy.viewState={...copy.viewState,...viewState}
  return {ws:next,applied:true}
}

export function scrollPane(ws,paneId,scrollTop){
  if(!pane(ws,paneId))return ws
  // Scroll is a high-frequency view update. Keep immutable history shared.
  return {...ws,panes:ws.panes.map(p=>p.id===paneId?{...p,viewState:{...p.viewState,scrollTop}}:p)}
}

export function swap(ws){
  if(ws.layoutMode==='maximized'||ws.panes.length<2)return ws
  const next=clone(ws), [a,b]=next.panes
  invalidatePaneRequests(next,a.id);invalidatePaneRequests(next,b.id)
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
  next.activePaneId=ws.saved.activePaneId
  next.maximizedPaneId=null;next.saved=null
  return next
}

export function visiblePaneIds(ws){
  if(ws.layoutMode==='maximized')return [ws.maximizedPaneId]
  return ws.panes.slice(0,ws.layoutMode==='three'?3:2).map(item=>item.id)
}

function snapshot(ws){
  return clone({context:ws.context,selection:ws.selection,activePaneId:ws.activePaneId,
    layoutMode:ws.layoutMode,ratio:ws.ratio,saved:ws.saved,maximizedPaneId:ws.maximizedPaneId,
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
  if(!available(entry.context)){
    // A failed navigation leaves the current entry active. Advancing the index
    // would make Back/Forward operate relative to a state never displayed.
    return {ws,missing:{reason:'snapshot-missing',snapshotId:entry.context?.snapshotId??null,
      action:'open-current',currentContext:clone(ws.context)}}
  }
  next.historyIndex=index
  next.context=entry.context;next.selection=entry.selection;next.activePaneId=entry.activePaneId
  next.related=[]  // Related results must be resolved again for the restored selection.
  next.panes=entry.panes
  next.layoutMode=entry.layoutMode||'two';next.ratio=entry.ratio??next.ratio
  next.saved=entry.saved??null;next.maximizedPaneId=entry.maximizedPaneId??null
  next.contextEpoch++;next.pending={}
  return {ws:next}
}

export function issueToken(ws,paneId,token){
  if(typeof token!=='string'||!token||Object.hasOwn(ws.pending,token))return ws
  const next={...ws,pending:{...ws.pending}}
  const target=pane(ws,paneId)
  if(!target)return ws
  for(const [key,request] of Object.entries(next.pending))if(request.paneId===paneId)delete next.pending[key]
  Object.defineProperty(next.pending,token,{value:{paneId,tabKey:target.activeTab,epoch:ws.contextEpoch,context:clone(ws.context)},
    enumerable:true,configurable:true,writable:true})
  return next
}

export function changeContext(ws,context){
  const next=clone(ws)
  next.contextEpoch=ws.contextEpoch+1
  next.context=clone(context)
  next.pending={};next.selection=null;next.related=[]
  for(const target of next.panes){
    target.tabs=target.tabs.map(tab=>({...tab,stale:tab.snapshotId!==context.snapshotId||tab.profileId!==context.profileId}))
  }
  return next
}

export function acceptResponse(ws,response){
  if(!response||!Object.hasOwn(ws.pending,response.token))return {accepted:false,reason:'unknown-or-cancelled-token'}
  const request=ws.pending[response.token]
  if(!request)return {accepted:false,reason:'unknown-or-cancelled-token'}
  if(request.epoch!==ws.contextEpoch||response.epoch!==ws.contextEpoch)return {accepted:false,reason:'epoch-mismatch'}
  if(response.snapshotId!==ws.context.snapshotId||response.profileId!==ws.context.profileId)return {accepted:false,reason:'context-mismatch'}
  for(const field of ['projectId','instanceRef']){
    if(ws.context[field]!=null&&response[field]!==ws.context[field])return {accepted:false,reason:'context-mismatch'}
  }
  const target=pane(ws,request.paneId)
  if(!target||target.activeTab!==request.tabKey||request.tabKey!==response.tabKey||
     !target.tabs.some(tab=>tabKey(tab)===response.tabKey&&tab.snapshotId===ws.context.snapshotId&&
       tab.profileId===ws.context.profileId))return {accepted:false,reason:'tab-mismatch'}
  return {accepted:true,paneId:request.paneId}
}

export const PANE_MINIMUM=360
export const THREE_PANE_WEIGHTS=Object.freeze({spec:40,rtl:35,pattern:25})
// 28px padding + 8px workspace divider + 8px compare divider + 2px section borders.
export const THREE_PANE_CHROME=46

export function threePaneMinimumWidth(){return PANE_MINIMUM*3+THREE_PANE_CHROME}

// Initial 40:35:25 widths, raised to the 360px floor; 'two' when the floors cannot fit.
export function threePaneLayout(width){
  const available=width-THREE_PANE_CHROME
  if(!Number.isFinite(available)||available<PANE_MINIMUM*3)return {mode:'two',panes:null}
  const raw=[THREE_PANE_WEIGHTS.spec,THREE_PANE_WEIGHTS.rtl,THREE_PANE_WEIGHTS.pattern]
  const panes=raw.map(w=>available*w/100)
  const pinned=new Set()
  for(let pass=0;pass<3;pass++){
    const short=panes.findIndex((p,i)=>!pinned.has(i)&&p<PANE_MINIMUM)
    if(short<0)break
    panes[short]=PANE_MINIMUM;pinned.add(short)
    const free=[0,1,2].filter(i=>!pinned.has(i))
    const rest=available-pinned.size*PANE_MINIMUM
    const weight=free.reduce((s,i)=>s+raw[i],0)
    for(const i of free)panes[i]=rest*raw[i]/weight
  }
  return {mode:'three',panes}
}

// 3→2 retreat only changes the layout mode; hidden panes keep tabs, pins and viewState (docs/70 §6.4).
export function retreatToTwo(ws){
  if(ws.layoutMode==='maximized')return ws
  const next=clone(ws)
  next.layoutMode='two'
  return next
}

// Only what docs/70 §6.4 decides is 'decided'/'fallback'; four panes and an unmeasurable width stay 'unknown'.
export function resolveLayout(width,requestedPanes=3){
  if(requestedPanes>3)return {status:'unknown',mode:null,panes:null,reason:'four-pane-undecided'}
  if(typeof width!=='number'||!Number.isFinite(width))return {status:'unknown',mode:null,panes:null,reason:'width-unknown'}
  const layout=threePaneLayout(width)
  return layout.mode==='three'?{status:'decided',...layout,reason:null}:{status:'fallback',...layout,reason:'below-pane-minimum'}
}

// Switching the layout never edits panes, so tabs, pins and viewState of a hidden pane survive.
export function applyLayout(ws,layout){
  if(layout.status==='unknown'||!layout.mode)return {ws,error:'layout-unknown'}
  if(ws.layoutMode==='maximized')return {ws,error:'maximized'}
  const next=clone(ws)
  next.layoutMode=layout.mode
  return {ws:next}
}
