// Bound the rendered links for one verification field without hiding links.
export function fieldPage(items,offset=0,size=20){
  if(!Number.isInteger(size)||size<1)throw Error('Invalid page size')
  const last=Math.max(0,Math.ceil(items.length/size)-1)*size
  const start=Math.max(0,Math.min(last,Math.floor((offset||0)/size)*size))
  return {items:items.slice(start,start+size),start,total:items.length,
    previous:start>0?start-size:null,next:start+size<items.length?start+size:null}
}

// Trace arrays are append-only within a snapshot.
const fieldsByTraceList=new WeakMap()
export function tracesForField(traces,field){
  let index=fieldsByTraceList.get(traces)
  if(!index||index.length!==traces.length){
    const fields=new Map()
    for(const trace of traces){
      const key=trace.from.fieldId
      if(!fields.has(key))fields.set(key,[])
      fields.get(key).push(trace)
    }
    index={length:traces.length,fields}
    fieldsByTraceList.set(traces,index)
  }
  return index.fields.get(field)||[]
}
