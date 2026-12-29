// Bound the rendered links for one verification field without hiding links.
export function fieldPage(items,offset=0,size=20){
  if(!Number.isInteger(size)||size<1)throw Error('Invalid page size')
  const last=Math.max(0,Math.ceil(items.length/size)-1)*size
  const start=Math.max(0,Math.min(last,Math.floor((offset||0)/size)*size))
  return {items:items.slice(start,start+size),start,total:items.length,
    previous:start>0?start-size:null,next:start+size<items.length?start+size:null}
}

// Stable snapshot arrays can be indexed once for selection restoration.
const positionsByList=new WeakMap()
export function itemPosition(items,id){
  let positions=positionsByList.get(items)
  if(!positions){
    positions=new Map(items.map((item,index)=>[item.id,index]))
    positionsByList.set(items,positions)
  }
  return positions.get(id)??-1
}

// Trace arrays are append-only within a snapshot.
const fieldsByTraceList=new WeakMap()
export function tracesForField(traces,field){
  let index=fieldsByTraceList.get(traces)
  if(!index||index.length>traces.length){
    index={length:0,fields:new Map()}
    fieldsByTraceList.set(traces,index)
  }
  if(index.length<traces.length){
    for(let i=index.length;i<traces.length;i++){
      const trace=traces[i], fields=index.fields
      const key=trace.from.fieldId
      if(!fields.has(key))fields.set(key,[])
      fields.get(key).push(trace)
    }
    index.length=traces.length
  }
  return index.fields.get(field)||[]
}

// A selected checkpoint must not enumerate unrelated observation fields.
export function checkpointEntries(fields,checkpoint){
  if(!fields)return []
  if(!checkpoint)return fields.entries()
  const value=fields.get(checkpoint)
  return value===undefined?[]:[[checkpoint,value]]
}

export function observedSummaries(fields,checkpoint){
  if(!fields)return []
  if(!checkpoint)return fields.values()
  const value=fields.get('observed/'+checkpoint)
  return value?[value]:[]
}

// Test or stimulus links alone do not identify an assertion/checker.
export function hasCheckerObservation(kinds){
  for(const kind of kinds)if(kind==='sva'||kind==='checker')return true
  return false
}

// Unresolved anchors cannot supply a usable checker location.
export function* observationKinds(ids,lookup){
  for(const id of ids){
    const anchor=lookup(id)
    if(anchor?.valid)yield lookup(anchor.artifact)?.artifactKind
  }
}

// Test implementations may be linked as stimulus (realized_by), while
// assertions are normally linked as observations (observed_by).
export function verificationSummaries(fields,checkpoint,includeStimulus=false,stimulusId=checkpoint){
  if(!fields)return []
  if(checkpoint){
    const observed=fields.get('observed/'+checkpoint)
    const stimulus=includeStimulus&&stimulusId&&fields.get('stimulus/'+stimulusId)
    return [observed,stimulus].filter(Boolean)
  }
  return (function*(){
    for(const field of fields.values())
      if(field.kind==='observed'||includeStimulus&&field.kind==='stimulus')yield field
  })()
}

// Project a growing list once per revision. A projector returns zero or more
// display entries for each source item; only the requested page is rendered.
const projectedLists=new WeakMap()
export function projectedFieldPage(items,offset,revision,project,size=20){
  let cached=projectedLists.get(items)
  if(!cached||cached.revision!==revision||cached.project!==project||cached.length>items.length){
    cached={revision,project,length:0,entries:[]}
    projectedLists.set(items,cached)
  }
  while(cached.length<items.length){
    const entries=project(items[cached.length])
    for(const entry of entries)cached.entries.push(entry)
    cached.length++
  }
  return fieldPage(cached.entries,offset,size)
}

const traceAnchorLists=new WeakMap()
export function traceAnchorPage(traces,offset,revision,lookup,size=20){
  let cached=traceAnchorLists.get(traces)
  if(!cached||cached.revision!==revision||cached.lookup!==lookup||cached.length>traces.length){
    cached={revision,lookup,length:0,anchors:[],approved:new Set()}
    traceAnchorLists.set(traces,cached)
  }
  while(cached.length<traces.length){
    const trace=traces[cached.length++]
    for(const ref of trace.anchors){
      const anchor=lookup(ref.anchorId)
      if(!anchor?.valid)continue
      cached.anchors.push(anchor)
      if(trace.reviewState==='approved')cached.approved.add(anchor.id)
    }
  }
  return {...fieldPage(cached.anchors,offset,size),approved:cached.approved}
}

const memberships=new WeakMap()
export function listMembership(items,revision){
  let cached=memberships.get(items)
  if(!cached||cached.revision!==revision||cached.length>items.length){
    cached={revision,length:0,values:new Set()};memberships.set(items,cached)
  }
  while(cached.length<items.length)cached.values.add(items[cached.length++])
  return cached.values
}
