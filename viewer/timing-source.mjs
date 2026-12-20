const MAX_BYTES=4*1024*1024

export async function readTimingSource(file,{signal,fetchPage=fetch}={}){
  if(!/^[A-Za-z0-9_-]+$/.test(file?.id||'')||!/^[a-f0-9]{64}$/.test(file?.hash||'')||
      !Number.isSafeInteger(file.lines)||file.lines<1||file.lines>200000)
    throw Error('チャートの版情報または行数を確認してください。')
  const parts=[],encoder=new TextEncoder()
  let first=1,bytes=0
  while(first<=file.lines){
    const response=await fetchPage('/api/lines/'+file.id+'/'+file.hash+'/'+first,{signal})
    if(!response.ok)throw Error('チャートを取得できません。版または行サイズを確認してください。')
    const page=await response.json()
    if(!Array.isArray(page)||!page.length||page.length>192||page.length>file.lines-first+1||
        page.some(line=>typeof line!=='string'))throw Error('チャートの行データが不正です。')
    const part=page.join('\n')+'\n'
    bytes+=encoder.encode(part).byteLength
    if(bytes>MAX_BYTES)throw Error('チャートは 4 MiB 以下にしてください。')
    parts.push(part);first+=page.length
  }
  return parts.join('')
}
