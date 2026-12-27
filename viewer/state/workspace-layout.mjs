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
export const workspaceStorageKey=(project,profile)=>
  'sael:workspace:v1:'+encodeURIComponent(project)+':'+encodeURIComponent(profile)

// Persist only navigation metadata. Source text and arbitrary settings are never included.
export function workspaceMetadata(input,context){
  if(!input||input.formatVersion!==1||!context||!identifier(context.projectId)||
    !identifier(context.profileId)||!identifier(context.snapshotId))return {status:'invalid'}
  if(input.projectId!==context.projectId||input.context?.profileId!==context.profileId)return {status:'foreign'}
  if(input.context?.snapshotId!==context.snapshotId)return {status:'unavailable'}
  const ratios=input.paneRatios
  if(!Array.isArray(ratios)||ratios.length!==2||ratios.some(v=>!finite(v)||v<=0||v>=100)||
    Math.abs(ratios[0]+ratios[1]-100)>0.01)return {status:'invalid'}
  if(!Array.isArray(input.panes)||input.panes.length!==2)return {status:'invalid'}
  const panes=input.panes.map((p,i)=>({id:i?'right':'left',
    artifactId:identifier(p?.artifactId)?p.artifactId:null,
    pinned:p?.pinned===true,follow:p?.follow===true,manual:p?.manual===true,
    viewState:{scrollTop:nonnegative(p?.viewState?.scrollTop)?p.viewState.scrollTop:0}}))
  return {status:'ok',state:{formatVersion:1,projectId:context.projectId,
    context:{snapshotId:context.snapshotId,profileId:context.profileId},paneRatios:[...ratios],panes,
    layoutMode:input.layoutMode==='stacked'?'stacked':'split',
    rightKind:['rtl','spec','pattern','sva','log','test','evidence','impact'].includes(input.rightKind)?input.rightKind:'rtl',
    selectionId:identifier(input.selectionId)?input.selectionId:null,
    navigatorState:{collapsed:input.navigatorState?.collapsed===true}}}
}

export function readWorkspaceMetadata(storage,context){
  try{
    const raw=storage.getItem(workspaceStorageKey(context.projectId,context.profileId))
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
    pendingCount:()=>pending.size
  }
}
