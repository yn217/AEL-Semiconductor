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
