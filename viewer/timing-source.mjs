const MAX_BYTES=4*1024*1024
const PAGE=192, CONCURRENCY=4

export async function readTimingSource(file,{signal,fetchPage=fetch}={}){
  if(!/^[A-Za-z0-9_-]+$/.test(file?.id||'')||!/^[a-f0-9]{64}$/.test(file?.hash||'')||
      !Number.isSafeInteger(file.lines)||file.lines<1||file.lines>200000)
    throw Error('チャートの版情報または行数を確認してください。')
  signal?.throwIfAborted()
  const parts=new Array(Math.ceil(file.lines/PAGE)),encoder=new TextEncoder()
  const controller=new AbortController(),abort=()=>controller.abort(signal.reason)
  signal?.addEventListener('abort',abort,{once:true})
  let next=0,bytes=0
  async function worker(){
    while(next<parts.length){
      controller.signal.throwIfAborted()
      const index=next++,first=index*PAGE+1
      const response=await fetchPage('/api/lines/'+file.id+'/'+file.hash+'/'+first,{signal:controller.signal})
      if(!response.ok)throw Error('チャートを取得できません。版または行サイズを確認してください。')
      const page=await response.json()
      controller.signal.throwIfAborted()
      // Core returns exactly PAGE rows except for the final window.
      if(!Array.isArray(page)||page.length!==Math.min(PAGE,file.lines-first+1)||
          page.some(line=>typeof line!=='string'))throw Error('チャートの行データが不正です。')
      const part=page.join('\n')+'\n'
      bytes+=encoder.encode(part).byteLength
      if(bytes>MAX_BYTES)throw Error('チャートは 4 MiB 以下にしてください。')
      parts[index]=part
    }
  }
  try{
    await Promise.all(Array.from({length:Math.min(CONCURRENCY,parts.length)},worker))
    controller.signal.throwIfAborted()
    return parts.join('')
  }catch(error){
    controller.abort()
    throw error
  }finally{signal?.removeEventListener('abort',abort)}
}
