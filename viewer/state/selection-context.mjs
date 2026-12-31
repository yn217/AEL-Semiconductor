// Stable discriminants accepted by the shared selection store. Artifact,
// Trace, Component and VerificationPattern are existing viewer identities.
export const selectionKinds=Object.freeze(['Document','SourceOccurrence','Requirement','RTLAnchor','Signal',
  'ConditionCell','State','Event','Sequence','Pattern','Checker','Run','Failure','Finding','ReviewObligation',
  'Gate','GraphNode','DiagramElement','Artifact','Trace','Component','VerificationPattern','Anchor',
  'VerificationObligation','Review','Waiver','EvidenceRun','GapAction','GapRecord','DecisionTable',
  'DomainDefinition','ResourceDefinition','OperationDefinition','InteractionCase'])
const knownSelectionKinds=new Set(selectionKinds)

// Selection notifications exclude pane rendering changes and preserve an
// event identity across derived handling. A→B→A still creates three events.
export function createSelectionChangePublisher(){
  const session=globalThis.crypto?.randomUUID?.()??String(Date.now())+'-'+Math.random().toString(36).slice(2)
  let previous=null,sequence=0
  return (context,{originPaneId=null,interactionKind='derived'}={})=>{
    const primary=context.primary
    const target=primary?Object.freeze({kind:primary.kind,id:primary.id,scope:primary.scope??null,revisionId:primary.revisionId??null}):null
    const key=JSON.stringify([context.project,context.snapshotId,context.profile,context.instance,
      target,context.related,context.temporal,context.condition])
    if(key===previous)return null
    previous=key
    return Object.freeze({eventId:session+':'+(++sequence),contextRevision:context.revision,
      originPaneId:originPaneId??primary?.originPaneId??null,interactionKind,target})
  }
}

// Shared identity and request fencing for the active workspace selection.
export function createSelectionContext(project,{cacheMaxBytes=4*1024*1024,cacheEntryBytes=512*1024}={}){
  let base=Object.freeze({...project})
  let primary=null,temporal=null,condition=null,related=Object.freeze([]),mode='rtl',revision=0,panes=Object.freeze({}),comparison=null,accessRevoked=false
  const lanes=new Map(), views=new Map(), cache=new Map(), revoked=new Set(), paneGenerations=new Map()
  let paneViews=Object.freeze({})
  const paneNames=['spec','rtl','verification']
  function cleanPaneView(v){
    if(!v||typeof v!=='object')return null
    const scroll=x=>Number.isFinite(x)&&x>=0?x:0
    return Object.freeze({scrollTop:scroll(v.scrollTop),scrollLeft:scroll(v.scrollLeft),
      pinned:v.pinned===true,follow:v.follow!==false,
      filter:typeof v.filter==='string'?v.filter.slice(0,256):'',
      focusId:typeof v.focusId==='string'&&/^[A-Za-z][A-Za-z0-9_.:-]{0,159}$/.test(v.focusId)?v.focusId:null})
  }
  const limit=32, statuses=new Set(['ok','partial','empty','unanalyzed','failed','cancelled','expired'])
  const byteLimit=Number.isSafeInteger(cacheMaxBytes)&&cacheMaxBytes>=0?cacheMaxBytes:0
  const entryLimit=Math.min(byteLimit,Number.isSafeInteger(cacheEntryBytes)&&cacheEntryBytes>=0?cacheEntryBytes:0)
  let cacheBytes=0
  // Bound traversal as well as retained data. Unknown or cyclic results are
  // never cached; the active query can still display them.
  function estimateBytes(value){
    const stack=[value],seen=new WeakSet()
    let bytes=0
    while(stack.length){
      const item=stack.pop(),type=typeof item
      if(item===null||type==='boolean'||type==='number'){bytes+=8}
      else if(type==='string')bytes+=16+item.length*2
      else if(type==='object'){
        if(seen.has(item))return Infinity
        seen.add(item)
        if(ArrayBuffer.isView(item))bytes+=32+item.byteLength
        else if(Array.isArray(item)){
          bytes+=32+item.length*8
          if(bytes>entryLimit)return Infinity
          for(const child of item)stack.push(child)
        }else{
          if(Object.getPrototypeOf(item)!==Object.prototype&&Object.getPrototypeOf(item)!==null)return Infinity
          bytes+=32
          for(const key in item)if(Object.hasOwn(item,key)){
            bytes+=16+key.length*2
            if(bytes>entryLimit)return Infinity
            stack.push(item[key])
          }
        }
      }else return Infinity
      if(bytes>entryLimit)return Infinity
    }
    return bytes
  }
  function removeCached(key){
    const entry=cache.get(key)
    if(entry){cacheBytes-=entry.bytes;cache.delete(key)}
  }
  function clearCache(){cache.clear();cacheBytes=0}
  function stop(lane){
    const entry=lanes.get(lane)
    if(entry){entry.controller.abort();lanes.delete(lane)}
  }
  function reset(){for(const lane of [...lanes.keys()])stop(lane);views.clear()}
  function canonicalRange(value,depth=0,budget={remaining:8192}){
    if(depth>8)throw Error('Query range is too deep')
    budget.remaining-=1+(typeof value==='string'?value.length:0)
    if(budget.remaining<0)throw Error('Query range is too large')
    if(value===null||typeof value==='string'||typeof value==='boolean'||Number.isFinite(value))return value
    if(Array.isArray(value)){
      if(value.length>budget.remaining)throw Error('Query range is too large')
      return Object.freeze(value.map(item=>canonicalRange(item,depth+1,budget)))
    }
    if(value&&Object.getPrototypeOf(value)===Object.prototype){
      const keys=[]
      for(const key in value)if(Object.hasOwn(value,key)){
        budget.remaining-=key.length+1
        if(budget.remaining<0)throw Error('Query range is too large')
        keys.push(key)
      }
      return Object.freeze(Object.fromEntries(keys.sort().map(key=>[key,canonicalRange(value[key],depth+1,budget)])))
    }
    throw Error('Invalid query range')
  }
  // Artifact and elaborated-instance IDs may contain path separators or indices.
  const stableId=v=>typeof v==='string'&&v.length>0&&v.length<=512&&!/[\u0000-\u001f\u007f]/.test(v)
  function selectionRecord(kind,id,metadata={}){
    if(!knownSelectionKinds.has(kind)||!stableId(id))return null
    const result={kind,id}
    if(metadata.originPaneId!=null){
      if(!stableId(metadata.originPaneId))return null
      result.originPaneId=metadata.originPaneId
    }
    if(metadata.revisionId!=null){
      if(typeof metadata.revisionId!=='string'||!metadata.revisionId.length||metadata.revisionId.length>256)return null
      result.revisionId=metadata.revisionId
    }
    if(metadata.scope!=null){
      try{
        if(Object.getPrototypeOf(metadata.scope)!==Object.prototype&&Object.getPrototypeOf(metadata.scope)!==null)return null
        const scope=canonicalRange(metadata.scope)
        if(JSON.stringify(scope).length>2048)return null
        // A selection from another workspace cannot become the active target.
        // Cross-revision comparisons use the separate comparison endpoints.
        const expected={projectId:base.project,snapshotId:base.snapshotId,profileId:base.profile,instanceId:base.instance}
        for(const [key,value] of Object.entries(expected))
          if(value!=null&&scope[key]!=null&&scope[key]!==value)return null
        result.scope=scope
      }catch{return null}
    }
    return Object.freeze(result)
  }
  function queryKey(options){
    for(const name of ['targetKind','targetRevision'])
      if(options[name]!=null&&!stableId(options[name]))throw Error('Invalid query target identity')
    const range=options.range==null?null:canonicalRange(options.range)
    const pane=options.pane??null
    const target=options.target??(pane?panes[pane]?.id:null)??primary?.id??null
    // IDs can be reused across kinds, revisions, scopes and source anchors.
    // A cached previous value must identify the same endpoint in full.
    const selectedEndpoint=pane?panes[pane]??null:primary
    const endpoint=options.target==null||selectedEndpoint?.id===options.target?selectedEndpoint:null
    const endpointKey=endpoint?[endpoint.kind,endpoint.id,endpoint.scope??null,
      endpoint.revisionId??null,endpoint.anchor??null]:null
    // Explicit targets may refer to a different revision or instance than the
    // current selection. Bind those fields even when the textual ID is shared.
    const targetIdentity=[options.targetKind??null,options.targetRevision??null,
      options.targetScope==null?null:canonicalRange(options.targetScope)]
    const analysis=options.analysis==null?null:canonicalRange(options.analysis)
    return JSON.stringify([base.project,base.revisionId,base.profile,options.instance??base.instance??null,
      target,pane,pane?panes[pane]?.kind??null:null,range,analysis,options.scope??null,
      base.snapshotId??null,base.domain??null,base.permissionRevision??null,comparison,endpointKey,targetIdentity])
  }
  function put(key,value){
    removeCached(key)
    const bytes=estimateBytes(value.data)+key.length*2+32
    if(bytes>entryLimit)return
    cache.set(key,{...value,bytes});cacheBytes+=bytes
    while(cache.size>limit||cacheBytes>byteLimit)removeCached(cache.keys().next().value)
  }
  function value(){return Object.freeze({...base,primary,related,temporal,condition,mode,revision,panes,comparison,paneViews})}
  function relatedRecords(items){
    if(!Array.isArray(items)||items.length>256)return null
    const result=[],seen=new Set()
    for(const item of items){
      const record=item&&selectionRecord(item.kind,item.id,item)
      if(!record)return null
      const key=JSON.stringify([record.kind,record.id,record.scope??null,record.revisionId??null])
      if(seen.has(key))return null
      seen.add(key);result.push(record)
    }
    return Object.freeze(result)
  }
  // A set is unordered. Pane navigation lists remain ordered through setRelated.
  // Origin is presentation metadata and never participates in target identity.
  function selectionSet(items){
    const records=relatedRecords(items)
    if(!records)return null
    const key=r=>JSON.stringify([r.kind,r.id,r.scope??null,r.revisionId??null])
    return Object.freeze([...records].sort((a,b)=>key(a)<key(b)?-1:key(a)>key(b)?1:0))
  }
  function temporalRecord(input){
    if(!input||typeof input!=='object')return null
    const ids=['snapshotId','profileId','eventId','instanceId','domainId']
    if(ids.some(k=>!stableId(input[k]))||input.snapshotId!==base.snapshotId||input.profileId!==base.profile)return null
    // A timeline can contain child instances of the workspace root. Only an
    // explicitly selected temporal scope constrains its instance and domain.
    const temporalScope=base.temporalScope
    if(temporalScope?.instanceId!=null&&input.instanceId!==temporalScope.instanceId||
      temporalScope?.domainId!=null&&input.domainId!==temporalScope.domainId)return null
    const result=Object.fromEntries(ids.map(k=>[k,input[k]]))
    if(!['expected','observed','solver_candidate'].includes(input.origin))return null
    result.origin=input.origin
    if(input.runId!=null){
      if(!stableId(input.runId))return null
      result.runId=input.runId
    }
    if(input.localEdge!=null){
      if(!Number.isSafeInteger(input.localEdge)||input.localEdge<0)return null
      result.localEdge=input.localEdge
    }
    if(input.phase!=null){
      if(!['pre_sample','sampled','post_update'].includes(input.phase))return null
      result.phase=input.phase
    }
    if(input.absoluteTime!=null){
      const t=input.absoluteTime
      if(!Number.isSafeInteger(t.tick)||t.tick<0||!stableId(t.unit)||!stableId(t.base))return null
      result.absoluteTime=Object.freeze({tick:t.tick,unit:t.unit,base:t.base})
    }
    return Object.freeze(result)
  }
  function conditionRecord(input){
    if(!input||input.projectId!==base.project||input.snapshotId!==base.snapshotId||
      input.profileId!==base.profile||(input.instanceId??null)!==(base.instance??null)||
      ![input.tableId,input.caseId,input.previewDigest].every(stableId))return null
    const assignments=input.assignments
    if(!assignments||Object.getPrototypeOf(assignments)!==Object.prototype)return null
    const entries=Object.entries(assignments)
    if(!entries.length||entries.length>256||entries.some(([axis,v])=>!stableId(axis)||typeof v!=='string'||v.length>256))return null
    return Object.freeze({projectId:input.projectId,snapshotId:input.snapshotId,profileId:input.profileId,
      instanceId:input.instanceId??null,tableId:input.tableId,caseId:input.caseId,previewDigest:input.previewDigest,
      assignments:Object.freeze(Object.fromEntries(entries.sort(([a],[b])=>a.localeCompare(b))))})
  }
  function identity(){
    return JSON.stringify(['project','profile','revisionId','snapshotId','instance','domain','permissionRevision'].map(k=>base[k]??null))
  }
  function comparisonEndpoint(endpoint){
    const fields=['snapshotId','profileId','instanceId','domain']
    if(!endpoint||fields.some(key=>typeof endpoint[key]!=='string'||!endpoint[key].trim()||endpoint[key].length>256))return null
    return Object.freeze(Object.fromEntries(fields.map(key=>[key,endpoint[key]])))
  }
  return {
    value,
    cacheStats(){return Object.freeze({entries:cache.size,bytes:cacheBytes,maxBytes:byteLimit})},
    // A checkpoint contains positions and identifiers only. Responses and
    // permission-scoped caches are never restored from history.
    checkpoint(){
      return structuredClone({schema:1,identity:identity(),primary,related,temporal,condition,mode,panes,comparison,paneViews})
    },
    restore(saved){
      if(accessRevoked||!saved||saved.schema!==1||saved.identity!==identity())return false
      const id=stableId
      const selection=v=>v&&selectionRecord(v.kind,v.id,v)
      if(saved.primary!==null&&!selection(saved.primary))return false
      const restoredTemporal=saved.temporal==null?null:temporalRecord(saved.temporal)
      if(saved.temporal!=null&&!restoredTemporal)return false
      const restoredCondition=saved.condition==null?null:conditionRecord(saved.condition)
      if(saved.condition!=null&&!restoredCondition)return false
      const restoredRelated=relatedRecords(saved.related??[])
      if(!restoredRelated)return false
      if(typeof saved.mode!=='string'||!/^[a-z][a-z_-]{0,31}$/.test(saved.mode))return false
      if(!saved.panes||typeof saved.panes!=='object'||Array.isArray(saved.panes))return false
      const next={}
      for(const [name,p] of Object.entries(saved.panes)){
        if(!['spec','rtl','verification'].includes(name)||!selection(p))return false
        let anchor=p.anchor??null
        if(anchor!==null&&typeof anchor!=='string'){
          const fields=['startLine','startColumn','endLine','endColumn']
          if(!anchor||fields.some(k=>!Number.isSafeInteger(anchor[k])||anchor[k]<1))return false
          anchor=Object.freeze(Object.fromEntries(fields.map(k=>[k,anchor[k]])))
          if(anchor.endLine<anchor.startLine||anchor.endLine===anchor.startLine&&anchor.endColumn<anchor.startColumn)return false
        }else if(typeof anchor==='string'&&!id(anchor))return false
        next[name]=Object.freeze({...selection(p),anchor})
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
      reset();clearCache();paneViews=Object.freeze(restoredViews)
      primary=saved.primary?selection(saved.primary):null
      related=restoredRelated;temporal=restoredTemporal;condition=restoredCondition
      mode=saved.mode;panes=Object.freeze(next);comparison=compare;revision++
      return true
    },
    compare(left,right){
      if(accessRevoked)return value()
      const leftEndpoint=comparisonEndpoint(left),rightEndpoint=comparisonEndpoint(right)
      if(!leftEndpoint||!rightEndpoint)throw Error('Complete comparison endpoint required')
      const next=Object.freeze({left:leftEndpoint,right:rightEndpoint})
      if(JSON.stringify(next)!==JSON.stringify(comparison)){comparison=next;revision++;reset();clearCache()}
      return value()
    },
    clearComparison(){
      if(comparison){comparison=null;revision++;reset();clearCache()}
      return value()
    },
    select(kind,id,metadata){
      if(accessRevoked)return value()
      // Re-selecting the same target (for example from another pane) is a
      // feedback event, not a new visit. Keep independent pane requests alive.
      const next=id?selectionRecord(kind,id,metadata):null
      if(id&&!next)return value()
      if((primary?.id??null)===(id??null)&&(!id||primary.kind===kind)&&
        (!metadata||JSON.stringify(primary?.scope??null)===JSON.stringify(next?.scope??null)&&
          (primary?.revisionId??null)===(next?.revisionId??null))){
        // A new user origin for the same target does not invalidate its requests.
        if(next?.originPaneId&&primary?.originPaneId!==next.originPaneId)primary=next
        return value()
      }
      primary=next;temporal=null;condition=null
      related=Object.freeze([])
      panes=Object.freeze({})
      revision++;reset()
      return value()
    },
    setCondition(input){
      if(accessRevoked)return value()
      const next=input==null?null:conditionRecord(input)
      if(input!=null&&!next||JSON.stringify(next)===JSON.stringify(condition))return value()
      condition=next;revision++;reset()
      return value()
    },
    setTemporal(input){
      if(accessRevoked)return value()
      const next=input==null?null:temporalRecord(input)
      if(input!=null&&!next||JSON.stringify(next)===JSON.stringify(temporal))return value()
      temporal=next;revision++;reset()
      return value()
    },
    setRelated(items){
      if(accessRevoked)return value()
      const next=relatedRecords(items)
      if(!next||JSON.stringify(next)===JSON.stringify(related))return value()
      related=next;revision++;reset()
      return value()
    },
    setRelatedSet(items){
      if(accessRevoked)return value()
      const next=selectionSet(items)
      if(!next)return value()
      // Preserve origin metadata from the first selection when the set is unchanged.
      const current=selectionSet(related)
      const identities=records=>JSON.stringify(records.map(r=>[r.kind,r.id,r.scope??null,r.revisionId??null]))
      if(current&&identities(current)===identities(next))return value()
      related=next;revision++;reset()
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
      return !accessRevoked&&paneNames.includes(name)&&!view?.pinned&&(explicit||!view||view.follow)
    },
    pane(pane,kind,id,anchor=null,metadata={}){
      if(accessRevoked)return value()
      if(!['spec','rtl','verification'].includes(pane))return value()
      const target=id?selectionRecord(kind,id,metadata):null
      if(id&&!target)return value()
      let normalizedAnchor=anchor
      try{
        if(anchor!==null){
          if(typeof anchor==='string'){if(!stableId(anchor))return value()}
          else if(typeof anchor==='object'&&!Array.isArray(anchor)){
            normalizedAnchor=canonicalRange(anchor)
            if(JSON.stringify(normalizedAnchor).length>2048)return value()
          }else return value()
        }
      }catch{return value()}
      const previous=panes[pane]
      if((previous?.id??null)===(id??null)&&(!id||(previous.kind===kind&&
        JSON.stringify(previous.anchor)===JSON.stringify(normalizedAnchor)&&
        JSON.stringify(previous.scope??null)===JSON.stringify(target.scope??null)&&
        (previous.revisionId??null)===(target.revisionId??null))))return value()
      paneGenerations.set(pane,(paneGenerations.get(pane)||0)+1)
      // A pane can change independently of the primary selection. Fence its
      // outstanding requests without disturbing other panes or their focus.
      for(const [lane,entry] of [...lanes])if(entry.ticket.pane===pane)stop(lane)
      for(const [lane,view] of views)if(view.pane===pane)views.delete(lane)
      const next={...panes}
      if(id)next[pane]=Object.freeze({...target,anchor:normalizedAnchor})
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
      reset();clearCache();base=Object.freeze({...next});primary=null;temporal=null;condition=null;related=Object.freeze([]);panes=Object.freeze({});paneViews=Object.freeze({});comparison=null;revision++
      return value()
    },
    begin(lane,options={}){
      if(options.scope!=null&&!stableId(options.scope))throw Error('Invalid query permission scope')
      if(accessRevoked||revoked.has(options.scope??null))throw Error('Query permission revoked')
      const pane=options.pane??null
      if(pane!==null&&!['spec','rtl','verification'].includes(pane))throw Error('Invalid query pane')
      const key=queryKey(options)
      stop(lane)
      const controller=new AbortController()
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
        reset();clearCache();primary=null;temporal=null;condition=null;related=Object.freeze([]);panes=Object.freeze({});paneViews=Object.freeze({});comparison=null;revision++
        return value()
      }
      if(!stableId(scope))throw Error('Invalid query permission scope')
      revoked.add(scope)
      for(const [lane,entry] of [...lanes])if(entry.ticket.scope===scope)stop(lane)
      for(const [key,entry] of cache)if(entry.scope===scope)removeCached(key)
      for(const [lane,view] of views)if(view.scope===scope)views.set(lane,Object.freeze({...view,status:'expired',data:undefined}))
      return value()
    },
    authorize(scope){
      if(scope===undefined)accessRevoked=false
      else {
        if(!stableId(scope))throw Error('Invalid query permission scope')
        revoked.delete(scope)
      }
    }
  }
}

// Cursor position and sampling phase are local to an event visit.
export function temporalVisitIdentity(time){
  return time?JSON.stringify([time.snapshotId,time.profileId,time.instanceId,time.domainId,time.runId??null,time.eventId]):null
}

// Explicit history entries let callers group a multi-pane navigation as one visit.
export function createSelectionHistory(context,limit=64){
  let entries=[],index=-1
  const capacity=Math.max(2,Math.min(256,Number.isSafeInteger(limit)?limit:64))
  function visit(){
    const next=context.checkpoint()
    // Scroll, focus and pane preferences update the current visit in place.
    const visitIdentity=({identity,primary,mode,condition,temporal,comparison})=>JSON.stringify([
      identity,primary?[primary.kind,primary.id,primary.scope??null,primary.revisionId??null]:null,
      mode,condition,temporalVisitIdentity(temporal),comparison])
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
  const time=context.temporal
  const event=time?[time.eventId,time.domainId,time.localEdge!=null?'cycle '+time.localEdge:null,
    time.phase,time.absoluteTime?time.absoluteTime.tick+' '+time.absoluteTime.unit+' / '+time.absoluteTime.base:null].filter(Boolean).join(' / '):null
  const condition=context.condition?context.condition.tableId+' / '+context.condition.caseId+
    ' · '+Object.entries(context.condition.assignments).map(([axis,value])=>axis+'='+value).join(', '):null
  return [context.profile||'profile 未指定',context.primary?.id||'対象未選択',event,condition].filter(Boolean).join(' · ')
}
