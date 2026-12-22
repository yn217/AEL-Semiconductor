export function unpackDisplaySpans(payload,artifact) {
  if(payload?.format!=='span4'||!(Array.isArray(payload.spans)||ArrayBuffer.isView(payload.spans))||payload.spans.length%4)
    throw Error('Invalid display spans')
  const data=payload.spans, anchors=[]
  for(let i=0;i<data.length;i+=4) {
    const startLine=data[i],startColumn=data[i+1],endLine=data[i+2],endColumn=data[i+3]
    anchors.push({kind:'Anchor',valid:true,artifact,snapshot:{span:{startLine,startColumn,endLine,endColumn}}})
  }
  return anchors
}
const littleEndian=new Uint8Array(new Uint16Array([1]).buffer)[0]===1
// A resized pane can keep its first line while changing the last line.
export function displayWindowKey(owner,artifact,first,last){
  return JSON.stringify([owner,artifact,first,last])
}
// Prefetched windows can contain millions of spans. Bound retained wire
// buffers by bytes as well as entry count.
function createByteCache(sizeOf,{maxBytes,maxEntries}){
  const entries=new Map()
  let bytes=0
  function remove(key){
    const entry=entries.get(key)
    if(!entry)return false
    bytes-=entry.bytes
    return entries.delete(key)
  }
  return {
    get size(){return entries.size},get bytes(){return bytes},
    has:key=>entries.has(key),delete:remove,keys:()=>entries.keys(),
    get(key){
      const entry=entries.get(key)
      if(!entry)return undefined
      entries.delete(key);entries.set(key,entry)
      return entry.value
    },
    set(key,value){
      remove(key)
      const size=sizeOf(value)
      if(!Number.isSafeInteger(size)||size>maxBytes||maxEntries<1)return
      while(entries.size&&(entries.size>=maxEntries||bytes+size>maxBytes))remove(entries.keys().next().value)
      entries.set(key,{value,bytes:size});bytes+=size
    }
  }
}
export function createDisplaySpanCache({maxBytes=16*1024*1024,maxEntries=8}={}){
  return createByteCache(value=>value?.spans?.buffer?.byteLength,{maxBytes,maxEntries})
}
// Packed indexes retain their backing buffer. Object indexes also retain
// anchors, interval trees and per-line maps, so budget them conservatively.
export function createDisplayWindowCache({maxBytes=32*1024*1024,maxEntries=8}={}){
  return createByteCache(value=>{
    if(!value||!Array.isArray(value.active))return NaN
    return 128+value.active.length*256+(value.index?.packed?.buffer?.byteLength||0)+
      (value.index?.items?.length||0)*512
  },{maxBytes,maxEntries})
}
export async function readDisplaySpans(response) {
  if(!response.ok)throw Error('Display ranges unavailable')
  const buffer=await response.arrayBuffer()
  if(buffer.byteLength%32)throw Error('Invalid display spans')
  if(littleEndian)return {format:'span4',spans:new Float64Array(buffer)}
  const view=new DataView(buffer),spans=new Float64Array(buffer.byteLength/8)
  for(let i=0;i<spans.length;i++)spans[i]=view.getFloat64(i*8,true)
  return {format:'span4',spans}
}
