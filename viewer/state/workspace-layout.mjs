// 77章 6.1 の寸法契約。入力はブラウザの CSS px viewport(物理解像度ではない)。
export const DIMENSIONS=Object.freeze({
  app:44,context:36,compareToolbar:36,paneTabs:34,location:28,trace:32,status:26,
  navigator:240,navigatorMin:180,navigatorMax:360,navigatorCollapsed:40,
  dividerHit:8,defaultRatio:[45,55],bodyMinHeight:240,paneMinWidth:360,
  drawerMin:120,drawerMax:480
})

const finite=value=>typeof value==='number'&&Number.isFinite(value)
const clamp=(v,lo,hi)=>Math.max(lo,Math.min(hi,v))

export function chromeHeight(){
  const d=DIMENSIONS
  return d.app+d.context+d.compareToolbar+d.paneTabs+d.location+d.trace+d.status
}

export function navigatorWidth(width,collapsed){
  const d=DIMENSIONS
  if(collapsed)return d.navigatorCollapsed
  return finite(width)?clamp(width,d.navigatorMin,d.navigatorMax):d.navigator
}

// 1920x1080 以上は開、1280x720 以下は折畳。間の閾値は仕様に無いため
// 推測せず 'unknown' を返し、呼び出し側は利用者設定を使う。
export function navigatorDefault(viewportWidth){
  if(!finite(viewportWidth)||viewportWidth<=0)return 'unknown'
  if(viewportWidth>=1920)return 'open'
  if(viewportWidth<=1280)return 'collapsed'
  return 'unknown'
}

export function drawerHeight(requested,viewportHeight){
  const d=DIMENSIONS
  if(!finite(viewportHeight)||viewportHeight<=0)return {status:'unknown',height:null}
  const room=viewportHeight-chromeHeight()-d.bodyMinHeight
  if(room<d.drawerMin)return {status:'unavailable',height:null,room}
  const want=finite(requested)?requested:d.drawerMin
  const height=clamp(want,d.drawerMin,Math.min(d.drawerMax,room))
  return {status:'ok',height,clamped:height!==want,room}
}

export function bodyHeight(viewportHeight,drawer=0){
  if(!finite(viewportHeight)||viewportHeight<=0)return null
  return viewportHeight-chromeHeight()-(finite(drawer)?drawer:0)
}

export function splitPaneWidths(available,ratio=DIMENSIONS.defaultRatio[0]){
  const d=DIMENSIONS
  const usable=available-d.dividerHit
  if(!finite(usable)||usable<2*d.paneMinWidth)return null
  const min=d.paneMinWidth/usable*100
  const left=usable*clamp(ratio,min,100-min)/100
  return {left,right:usable-left}
}

// 2 pane の下限を満たせない場合は単 pane に切り替える(両 pane の状態は保持)。
export function computeWorkspaceLayout({width,height,navigatorCollapsed,navigatorPx,ratio,drawer}={}){
  if(!finite(width)||!finite(height)||width<=0||height<=0)return {status:'unknown'}
  const collapsed=navigatorCollapsed??(navigatorDefault(width)==='collapsed')
  const nav=navigatorWidth(navigatorPx,collapsed)
  const dr=drawer===undefined?null:drawerHeight(drawer,height)
  const widths=splitPaneWidths(width-nav,ratio)
  const body=bodyHeight(height,dr?.height??0)
  return {
    status:'ok',navigator:nav,navigatorDefault:navigatorDefault(width),
    drawer:dr,body,
    mode:widths?'split':'single',panes:widths,
    bodyBelowMinimum:body<DIMENSIONS.bodyMinHeight
  }
}

// 単 pane 切替は表示対象だけを変え、選択・タブ・位置は触らない。
export function switchSinglePane(state,target){
  if(target!=='left'&&target!=='right')return state
  return {...state,activePane:target}
}

export const LAYOUT_SAVE_DEBOUNCE_MS=300

const identifier=v=>typeof v==='string'&&/^[A-Za-z0-9_][A-Za-z0-9_.:-]{0,199}$/.test(v)
const nonnegative=v=>Number.isSafeInteger(v)&&v>=0
const object=v=>v!==null&&typeof v==='object'&&!Array.isArray(v)
const metadata=(value,keys)=>!object(value)?{}:Object.fromEntries(Object.entries(value)
  .filter(([key,v])=>keys.includes(key)&&(v===null||typeof v==='boolean'||identifier(v))))

// Store a focus destination only when it identifies a supported source pane.
export function workspacePaneFocus(value){
  return object(value)&&['spec','rtl','verification'].includes(value.pane)&&identifier(value.id)
    ? {pane:value.pane,id:value.id}:null
}

// Source text and arbitrary search queries never enter persisted navigation state.
export function workspaceViewState(view){
  if(!object(view))return {}
  const result={}
  if(identifier(view.anchor))result.anchor=view.anchor
  // A source row may be partially clipped above its pane. Its offset is
  // relative to the pane, so negative values are meaningful.
  if(finite(view.rowOffset))result.rowOffset=view.rowOffset
  for(const key of ['scroll','cursor']){
    const v=view[key]
    if(finite(v)&&v>=0)result[key]=v
    else if(object(v))result[key]=Object.fromEntries(Object.entries(v)
      .filter(([k,n])=>['top','left','line','column'].includes(k)&&finite(n)&&n>=0))
  }
  if(Array.isArray(view.fold))result.fold=view.fold.filter(identifier)
  if(object(view.search))result.search=Object.fromEntries(Object.entries(view.search)
    .filter(([k,v])=>(k==='active'&&typeof v==='boolean')||(k==='matchIndex'&&nonnegative(v))))
  else if(typeof view.search==='string')
    result.search=/^[A-Za-z0-9_]{1,16}$/.test(view.search)?view.search:{active:!!view.search}
  return result
}

// Manual source tabs capture a line and its position relative to the pane.
// Keep that offset separate from an absolute scrollTop.
export function sourceTabViewState(line,scroll){
  const view={}
  if(Number.isSafeInteger(line)&&line>0)view.cursor={line}
  if(Array.isArray(scroll)){
    if(finite(scroll[0])&&scroll[0]>=0)view.scroll={left:scroll[0]}
    if(finite(scroll[1]))view.rowOffset=scroll[1]
  }
  return view
}

export function sourceTabPosition(view={}){
  const line=Number.isSafeInteger(view.cursor?.line)&&view.cursor.line>0?view.cursor.line:null
  // Earlier workspace versions stored the row offset in scroll.top.
  const offset=finite(view.rowOffset)?view.rowOffset:finite(view.scroll?.top)?view.scroll.top:null
  const left=finite(view.scroll?.left)&&view.scroll.left>=0?view.scroll.left:0
  return {line,scroll:line!==null&&offset!==null?[left,offset]:null}
}

// The pinned requirement can differ from the currently selected one.
// Older workspaces recorded only the boolean and used the selection as pin.
export function workspacePinnedId(filters){
  if(filters?.pinned!==true)return null
  if(Object.hasOwn(filters,'pinnedId'))return identifier(filters.pinnedId)?filters.pinnedId:null
  return identifier(filters.selectionId)?filters.selectionId:null
}

export function defaultWorkspaceState(projectId){
  return {formatVersion:1,projectId,context:{},layoutMode:'split',paneRatios:[45,55],panes:[],
    navigatorState:{open:true,width:240},drawerState:{open:false},filters:{},history:[],updatedAt:null}
}

// Restore a project-scoped candidate. Missing snapshots remain visible as
// unavailable tabs until the user explicitly chooses the current version.
export function restoreWorkspaceState(raw,context,availableSnapshots=[]){
  const defaults=defaultWorkspaceState(context?.projectId)
  const diagnostics=[]
  const fail=code=>({state:defaults,diagnostics:[{code}]})
  if(!context||!identifier(context.projectId)||!identifier(context.profileId)||!identifier(context.snapshotId))
    return fail('context-unknown')
  if(!object(raw))return fail('corrupt')
  if(raw.projectId!==context.projectId)return fail('project-mismatch')
  if(raw.context?.projectId&&raw.context.projectId!==context.projectId)return fail('project-mismatch')
  if(raw.formatVersion!==1)return fail('format-version')
  if(raw.context?.profileId&&raw.context.profileId!==context.profileId)return fail('profile-mismatch')
  if((raw.context?.instanceId||null)!==(context.instanceId||null))return fail('instance-mismatch')
  if(!['context','layoutMode','paneRatios','panes','navigatorState','drawerState','filters','history','updatedAt']
    .every(k=>Object.hasOwn(raw,k)))return fail('corrupt')
  const state={...defaults,context:metadata(raw.context,['projectId','snapshotId','profileId','instanceId','instancePath'])}
  const field=(name)=>diagnostics.push({code:'field',field:name})
  if(['split','single','stacked'].includes(raw.layoutMode))state.layoutMode=raw.layoutMode
  else field('layoutMode')
  const ratios=raw.paneRatios
  if(Array.isArray(ratios)&&ratios.length===2&&ratios.every(v=>finite(v)&&v>0)&&Math.abs(ratios[0]+ratios[1]-100)<1e-6)
    state.paneRatios=[...ratios]
  else field('paneRatios')
  const nav=raw.navigatorState,drawer=raw.drawerState
  if(object(nav)&&typeof nav.open==='boolean'&&finite(nav.width))
    state.navigatorState={open:nav.open,width:navigatorWidth(nav.width,false)}
  else field('navigatorState')
  if(object(drawer)&&typeof drawer.open==='boolean'){
    state.drawerState={open:drawer.open}
    if(finite(drawer.height))state.drawerState.height=clamp(drawer.height,120,480)
  }else field('drawerState')
  state.filters=metadata(raw.filters,['kind','status','profileId','scopeId','includeUnresolved',
    'rightKind','selectionId','follow','selectionSync','pinned','pinnedId'])
  state.paneFocus=workspacePaneFocus(raw.paneFocus)
  state.history=Array.isArray(raw.history)?raw.history.slice(-256).filter(v=>identifier(v)||object(v))
    .map(v=>identifier(v)?v:metadata(v,['id','artifactId','anchorId','snapshotId','profileId','instanceId','selectionId'])):[]
  state.updatedAt=typeof raw.updatedAt==='string'&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,3})?Z$/.test(raw.updatedAt)?raw.updatedAt:null
  const snapshots=new Set(availableSnapshots)
  if(!Array.isArray(raw.panes))field('panes')
  else for(const pane of raw.panes){
    if(!object(pane)||!identifier(pane.id)||!Array.isArray(pane.tabs)){field('panes');continue}
    const restored={id:pane.id,tabs:[]}
    for(const tab of pane.tabs){
      if(!object(tab)||!identifier(tab.id)){field('tabs');continue}
      const item={id:tab.id,snapshotId:identifier(tab.snapshotId)?tab.snapshotId:null,
        viewState:workspaceViewState(tab.viewState)}
      if(identifier(tab.profileId))item.profileId=tab.profileId
      if(identifier(tab.instanceId))item.instanceId=tab.instanceId
      if(item.snapshotId&&snapshots.has(item.snapshotId)&&(!item.profileId||item.profileId===context.profileId)&&
          (item.instanceId||null)===(context.instanceId||null))
        item.status='ready'
      else{
        item.status='unavailable'
        item.switchToCurrent={snapshotId:context.snapshotId,requiresExplicitAction:true}
        diagnostics.push({code:'snapshot-unavailable',tab:item.id})
      }
      restored.tabs.push(item)
    }
    if(identifier(pane.activeTab)&&restored.tabs.some(t=>t.id===pane.activeTab))restored.activeTab=pane.activeTab
    state.panes.push(restored)
  }
  return {state,diagnostics}
}

export function switchWorkspaceTabToCurrent(tab,context,confirmed=false){
  if(!confirmed||tab?.status!=='unavailable'||!identifier(tab.id)||
    !identifier(context?.snapshotId)||!identifier(context?.profileId))return null
  return {id:tab.id,snapshotId:context.snapshotId,profileId:context.profileId,
    ...(identifier(context.instanceId)?{instanceId:context.instanceId}:{}),viewState:{},status:'ready'}
}
export const workspaceStorageKey=(project,profile,instance=null)=>
  'sael:workspace:v1:'+encodeURIComponent(project)+':'+encodeURIComponent(profile)+
    (instance?':instance:'+encodeURIComponent(instance):'')

// Persist only navigation metadata. Source text and arbitrary settings are never included.
export function workspaceMetadata(input,context){
  if(!input||input.formatVersion!==1||!context||!identifier(context.projectId)||
    !identifier(context.profileId)||!identifier(context.snapshotId))return {status:'invalid'}
  if(input.projectId!==context.projectId||input.context?.profileId!==context.profileId)return {status:'foreign'}
  if(input.context?.snapshotId!==context.snapshotId)return {status:'unavailable'}
  if((input.context?.instanceId||null)!==(context.instanceId||null))return {status:'unavailable'}
  const ratios=input.paneRatios
  if(!Array.isArray(ratios)||ratios.length!==2||ratios.some(v=>!finite(v)||v<=0||v>=100)||
    Math.abs(ratios[0]+ratios[1]-100)>0.01)return {status:'invalid'}
  if(!Array.isArray(input.panes)||input.panes.length!==2)return {status:'invalid'}
  const panes=input.panes.map((p,i)=>({id:i?'right':'left',
    artifactId:identifier(p?.artifactId)?p.artifactId:null,
    pinned:p?.pinned===true,follow:p?.follow===true,manual:p?.manual===true,
    viewState:{...workspaceViewState(p?.viewState),scrollTop:nonnegative(p?.viewState?.scrollTop)?p.viewState.scrollTop:0}}))
  return {status:'ok',state:{formatVersion:1,projectId:context.projectId,
    context:{snapshotId:context.snapshotId,profileId:context.profileId,
      ...(identifier(context.instanceId)?{instanceId:context.instanceId}:{})},paneRatios:[...ratios],panes,
    layoutMode:input.layoutMode==='stacked'?'stacked':'split',
    rightKind:['rtl','spec','pattern','sva','log','test','evidence','impact'].includes(input.rightKind)?input.rightKind:'rtl',
    selectionId:identifier(input.selectionId)?input.selectionId:null,
    navigatorState:{collapsed:input.navigatorState?.collapsed===true}}}
}

export function readWorkspaceMetadata(storage,context){
  try{
    const raw=storage.getItem(workspaceStorageKey(context.projectId,context.profileId,context.instanceId))
    return raw===null?{status:'missing'}:workspaceMetadata(JSON.parse(raw),context)
  }catch{return {status:'invalid'}}
}

// Writes pending layout values; a failed write keeps the stored value untouched and reports it.
export function createLayoutSaver(storage,onFailure,delay=LAYOUT_SAVE_DEBOUNCE_MS){
  const pending=new Map()
  let timer=0
  function flush(){
    clearTimeout(timer);timer=0
    for(const [key,value] of [...pending]){
      pending.delete(key)
      try{storage.setItem(key,value)}catch(error){onFailure?.({key,value,error})}
    }
  }
  return {
    schedule(key,value){
      pending.set(key,String(value))
      clearTimeout(timer);timer=setTimeout(flush,delay)
    },
    flush,
    discard(){
      clearTimeout(timer);timer=0;pending.clear()
    },
    pendingCount:()=>pending.size
  }
}

// Keep the most recently visited distinct targets when persisting a session.
export function recentWorkspaceHistory(previous,visits,current,limit=256){
  const capacity=Math.max(1,Math.min(256,Number.isSafeInteger(limit)?limit:256))
  const ordered=new Map()
  for(const id of [...previous.slice(-capacity),...visits.slice(-capacity),current]){
    if(!identifier(id))continue
    ordered.delete(id);ordered.set(id,true)
  }
  return [...ordered.keys()].slice(-capacity)
}
