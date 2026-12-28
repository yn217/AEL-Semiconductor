// Shared identity and request fencing for the active workspace selection.
export function createSelectionContext(project){
  let base=Object.freeze({...project})
  let primary=null,mode='rtl',revision=0,panes=Object.freeze({}),comparison=null,accessRevoked=false
  const lanes=new Map(), views=new Map(), cache=new Map(), revoked=new Set(), paneGenerations=new Map()
  let paneViews=Object.freeze({})
  const paneNames=['spec','rtl','verification']
  function cleanPaneView(v){
    if(!v||typeof v!=='object')return null
    const scroll=x=>Number.isFinite(x)&&x>=0?x:0
    return Object.freeze({scrollTop:scroll(v.scrollTop),scrollLeft:scroll(v.scrollLeft),
      pinned:v.pinned===true,follow:v.follow===true,
      filter:typeof v.filter==='string'?v.filter.slice(0,256):'',
      focusId:typeof v.focusId==='string'&&/^[A-Za-z][A-Za-z0-9_.:-]{0,159}$/.test(v.focusId)?v.focusId:null})
  }
  const limit=32, statuses=new Set(['ok','partial','empty','unanalyzed','failed','cancelled','expired'])
  function stop(lane){
    const entry=lanes.get(lane)
    if(entry){entry.controller.abort();lanes.delete(lane)}
  }
  function reset(){for(const lane of [...lanes.keys()])stop(lane);views.clear()}
  function queryKey(options){
    const range=options.range==null?null:JSON.stringify(options.range)
    const pane=options.pane??null
    const target=options.target??(pane?panes[pane]?.id:null)??primary?.id??null
    return JSON.stringify([base.project,base.revisionId,base.profile,options.instance??base.instance??null,
      target,pane,pane?panes[pane]?.kind??null:null,range,options.analysis??null,options.scope??null,
      base.snapshotId??null,base.domain??null,comparison])
  }
  function put(key,value){
    cache.delete(key);cache.set(key,value)
    while(cache.size>limit)cache.delete(cache.keys().next().value)
  }
  function value(){return Object.freeze({...base,primary,mode,revision,panes,comparison,paneViews})}
  function identity(){
    return JSON.stringify(['project','profile','revisionId','snapshotId','instance','domain'].map(k=>base[k]??null))
  }
  function comparisonEndpoint(endpoint){
    const fields=['snapshotId','profileId','instanceId','domain']
    if(!endpoint||fields.some(key=>typeof endpoint[key]!=='string'||!endpoint[key].trim()||endpoint[key].length>256))return null
    return Object.freeze(Object.fromEntries(fields.map(key=>[key,endpoint[key]])))
  }
  return {
    value,
    // A checkpoint contains positions and identifiers only. Responses and
    // permission-scoped caches are never restored from history.
    checkpoint(){
      return structuredClone({schema:1,identity:identity(),primary,mode,panes,comparison,paneViews})
    },
    restore(saved){
      if(accessRevoked||!saved||saved.schema!==1||saved.identity!==identity())return false
      const id=v=>typeof v==='string'&&/^[A-Za-z][A-Za-z0-9_.:-]{0,159}$/.test(v)
      const selection=v=>v&&id(v.kind)&&id(v.id)
      if(saved.primary!==null&&!selection(saved.primary))return false
      if(typeof saved.mode!=='string'||!/^[a-z][a-z_-]{0,31}$/.test(saved.mode))return false
      if(!saved.panes||typeof saved.panes!=='object'||Array.isArray(saved.panes))return false
      const next={}
      for(const [name,p] of Object.entries(saved.panes)){
        if(!['spec','rtl','verification'].includes(name)||!selection(p))return false
        let anchor=p.anchor??null
        if(anchor!==null&&typeof anchor!=='string'){
          const fields=['startLine','startColumn','endLine','endColumn']
          if(!anchor||fields.some(k=>!Number.isSafeInteger(anchor[k])||anchor[k]<1))return false
          anchor=Object.fromEntries(fields.map(k=>[k,anchor[k]]))
          if(anchor.endLine<anchor.startLine||anchor.endLine===anchor.startLine&&anchor.endColumn<anchor.startColumn)return false
        }else if(typeof anchor==='string'&&!id(anchor))return false
        next[name]=Object.freeze({kind:p.kind,id:p.id,anchor})
      }
      let compare=null
      if(saved.comparison){
        const left=comparisonEndpoint(saved.comparison.left),right=comparisonEndpoint(saved.comparison.right)
        if(!left||!right)return false
        compare=Object.freeze({left,right})
      }
      const restoredViews={}
      for(const name of paneNames){
        const v=cleanPaneView(saved.paneViews?.[name])
        if(v)restoredViews[name]=v
      }
      reset();cache.clear();paneViews=Object.freeze(restoredViews)
      primary=saved.primary?Object.freeze({kind:saved.primary.kind,id:saved.primary.id}):null
      mode=saved.mode;panes=Object.freeze(next);comparison=compare;revision++
      return true
    },
    compare(left,right){
      const leftEndpoint=comparisonEndpoint(left),rightEndpoint=comparisonEndpoint(right)
      if(!leftEndpoint||!rightEndpoint)throw Error('Complete comparison endpoint required')
      const next=Object.freeze({left:leftEndpoint,right:rightEndpoint})
      if(JSON.stringify(next)!==JSON.stringify(comparison)){comparison=next;revision++;reset();cache.clear()}
      return value()
    },
    clearComparison(){
      if(comparison){comparison=null;revision++;reset();cache.clear()}
      return value()
    },
    select(kind,id){
      primary=id?Object.freeze({kind,id}):null
      panes=Object.freeze({})
      revision++;reset()
      return value()
    },
    paneView(name,patch){
      if(!paneNames.includes(name))return value()
      const view=cleanPaneView({...paneViews[name],...patch})
      paneViews=Object.freeze({...paneViews,[name]:view})
      return value()
    },
    canReveal(name,explicit=false){
      const view=paneViews[name]
      return paneNames.includes(name)&&!view?.pinned&&(explicit||!view||view.follow)
    },
    pane(pane,kind,id,anchor=null){
      if(!['spec','rtl','verification'].includes(pane))return value()
      const previous=panes[pane]
      if((previous?.id??null)===(id??null)&&(!id||(previous.kind===kind&&
        JSON.stringify(previous.anchor)===JSON.stringify(anchor))))return value()
      paneGenerations.set(pane,(paneGenerations.get(pane)||0)+1)
      // A pane can change independently of the primary selection. Fence its
      // outstanding requests without disturbing other panes or their focus.
      for(const [lane,entry] of [...lanes])if(entry.ticket.pane===pane)stop(lane)
      for(const [lane,view] of views)if(view.pane===pane)views.delete(lane)
      const next={...panes}
      if(id)next[pane]=Object.freeze({kind,id,anchor:anchor&&typeof anchor==='object'?Object.freeze({...anchor}):anchor})
      else delete next[pane]
      panes=Object.freeze(next)
      return value()
    },
    mode(kind){
      if(mode!==kind){mode=kind;revision++;reset()}
      return value()
    },
    context(next){
      // A different backend identity invalidates every outstanding response and cached value.
      reset();cache.clear();base=Object.freeze({...next});primary=null;panes=Object.freeze({});paneViews=Object.freeze({});comparison=null;revision++
      return value()
    },
    begin(lane,options={}){
      if(accessRevoked||revoked.has(options.scope??null))throw Error('Query permission revoked')
      const pane=options.pane??null
      if(pane!==null&&!['spec','rtl','verification'].includes(pane))throw Error('Invalid query pane')
      stop(lane)
      const controller=new AbortController(), key=queryKey(options)
      const paneGeneration=pane===null?null:(paneGenerations.get(pane)||0)
      const ticket=Object.freeze({lane,revision,key,pane,paneGeneration,scope:options.scope??null,signal:controller.signal,nonce:Symbol(lane)})
      lanes.set(lane,{ticket,controller})
      // Cached data is only an explicitly marked previous value while a new request runs.
      const cached=options.scope!=null?cache.get(key):undefined
      views.set(lane,Object.freeze({key,pane,scope:ticket.scope,status:'loading',data:cached?.data}))
      return ticket
    },
    accepts(ticket){return !!ticket&&!ticket.signal.aborted&&ticket.revision===revision&&
      (ticket.pane===null||ticket.paneGeneration===(paneGenerations.get(ticket.pane)||0))&&lanes.get(ticket.lane)?.ticket===ticket},
    finish(ticket,status,data){
      if(!statuses.has(status))throw Error('Invalid query status')
      if(!this.accepts(ticket))return false
      lanes.delete(ticket.lane)
      const value=(status==='ok'||status==='partial')?data:undefined
      if(ticket.scope!=null&&(status==='ok'||status==='partial'))put(ticket.key,{scope:ticket.scope,data:value})
      views.set(ticket.lane,Object.freeze({key:ticket.key,pane:ticket.pane,scope:ticket.scope,status,data:value}))
      return true
    },
    view(lane){return views.get(lane)||null},
    cancel(lane){
      stop(lane)
      const view=views.get(lane)
      if(view)views.set(lane,Object.freeze({...view,status:'cancelled',data:undefined}))
    },
    revoke(scope){
      // Revoke both pending requests and previously displayed/cached data.
      if(scope===undefined){
        accessRevoked=true
        reset();cache.clear();primary=null;panes=Object.freeze({});paneViews=Object.freeze({});comparison=null;revision++
        return value()
      }
      revoked.add(scope)
      for(const [lane,entry] of [...lanes])if(entry.ticket.scope===scope)stop(lane)
      for(const [key,entry] of cache)if(entry.scope===scope)cache.delete(key)
      for(const [lane,view] of views)if(view.scope===scope)views.set(lane,Object.freeze({...view,status:'expired',data:undefined}))
      return value()
    },
    authorize(scope){
      if(scope===undefined)accessRevoked=false
      else revoked.delete(scope)
    }
  }
}

// Explicit history entries let callers group a multi-pane navigation as one visit.
export function createSelectionHistory(context,limit=64){
  let entries=[],index=-1
  const capacity=Math.max(2,Math.min(256,Number.isSafeInteger(limit)?limit:64))
  function visit(){
    const next=context.checkpoint()
    // Scroll, focus and pane preferences update the current visit in place.
    const visitIdentity=({paneViews,...selection})=>JSON.stringify(selection)
    if(index>=0&&visitIdentity(entries[index])===visitIdentity(next)){
      entries[index]=next
      return false
    }
    entries=entries.slice(0,index+1);entries.push(next)
    if(entries.length>capacity)entries.shift()
    index=entries.length-1;return true
  }
  function move(step){
    const n=index+step
    if(n<0||n>=entries.length||!context.restore(entries[n]))return false
    index=n;return true
  }
  return {visit,back:()=>move(-1),forward:()=>move(1),clear(){entries=[];index=-1}}
}

export function describeSelection(context){
  return [context.profile||'profile 未指定',context.primary?.id||'対象未選択'].join(' · ')
}
