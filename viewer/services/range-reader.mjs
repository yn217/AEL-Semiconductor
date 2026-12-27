// Bound concurrent requests while retaining the input order.
export async function mapConcurrent(items, limit, fn) {
  if(!Number.isSafeInteger(limit)||limit<1)throw new RangeError('Concurrency must be a positive integer')
  const result=new Array(items.length)
  let next=0, failed=false
  async function worker(){
    while(!failed&&next<items.length){
      const index=next++
      try{result[index]=await fn(items[index],index)}
      catch(error){failed=true;throw error}
    }
  }
  await Promise.all(Array.from({length:Math.min(limit,items.length)},worker))
  return result
}

export function createRangeReader(signal) {
  const pending=new Map()
  return function read(file,span,page){
    if(signal?.aborted)return Promise.reject(signal.reason)
    const {startLine:lo,startColumn:a,endLine:hi,endColumn:b}=span
    if(!file||lo<1||hi<lo||hi>file.lines||hi-lo>=page||a<1||b<1||(lo===hi&&a>=b))
      return Promise.reject(Error('行・列の範囲を確認してください。'))
    const key=[file.id,file.hash,lo,a,hi,b].join('/')
    if(pending.has(key)){
      const cached=pending.get(key)
      pending.delete(key);pending.set(key,cached)
    }else{
      const request=(async()=>{
        const response=await fetch('/api/range/'+key,{signal})
        if(!response.ok){
          const error=Error(response.status===409?'原文の版が変わりました。最新版を読み込んでください。':
            '原文の範囲を確認してください。')
          error.status=response.status
          throw error
        }
        const data=await response.json()
        signal?.throwIfAborted()
        return data.text
      })()
      pending.set(key,request)
      if(pending.size>128)pending.delete(pending.keys().next().value)
      request.catch(()=>{if(pending.get(key)===request)pending.delete(key)})
    }
    return pending.get(key)
  }
}

// Preview large anchors without treating an excerpt as the complete source
// used for anchor hashing. Keep the original span for navigation and review.
export async function readRangePreview(read,file,span,page,signal) {
  const readChecked=async range=>{
    signal?.throwIfAborted()
    const text=await read(file,range,page)
    signal?.throwIfAborted()
    return text
  }
  try {
    if(span.endLine-span.startLine>=page)throw Object.assign(Error('Range exceeds page'),{status:400})
    const text=await readChecked(span)
    return {text,truncated:false}
  } catch(error) {
    if(signal?.aborted||error.name==='AbortError')throw error
    if(error.status===404)return {text:null,truncated:true}
    if(error.status!==400)throw error
    if(span.endLine===span.startLine){
      // Columns count Unicode code points. Four UTF-8 bytes per code point
      // keeps this prefix within the Core's 64 KiB response limit.
      let length=Math.min(16384,span.endColumn-span.startColumn-1)
      while(length>0){
        signal?.throwIfAborted()
        const prefix={...span,endColumn:span.startColumn+length}
        try{return {text:await readChecked(prefix),truncated:true}}
        catch(prefixError){
          if(signal?.aborted||prefixError.name==='AbortError'||![400,404].includes(prefixError.status))throw prefixError
          length=Math.floor(length/2)
        }
      }
    }
    if(span.endLine>span.startLine) {
      const lines=Math.min(16,page-1,span.endLine-span.startLine)
      for(const count of new Set([lines,1])){
        if(count<1)continue
        const prefix={startLine:span.startLine,startColumn:span.startColumn,
          endLine:span.startLine+count,endColumn:1}
        try{return {text:await readChecked(prefix),truncated:true}}
        catch(prefixError){
          if(signal?.aborted||prefixError.name==='AbortError'||![400,404].includes(prefixError.status))throw prefixError
        }
      }
      // A single very long first line can exceed the byte limit even for a
      // one-line prefix. Recover a bounded column excerpt for navigation.
      for(let length=16384;length>=1;length=Math.floor(length/2)){
        signal?.throwIfAborted()
        const prefix={startLine:span.startLine,startColumn:span.startColumn,
          endLine:span.startLine,endColumn:span.startColumn+length}
        try{return {text:await readChecked(prefix),truncated:true}}
        catch(prefixError){
          if(signal?.aborted||prefixError.name==='AbortError'||![400,404].includes(prefixError.status))throw prefixError
        }
      }
    }
    return {text:null,truncated:true}
  }
}
