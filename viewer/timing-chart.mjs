// Read-only projection of the Timing Chart Editor's v2 source-time values.
// This does not infer a clock domain, RTL identity, or simulation provenance.
export function parseTimingChart(text){
  const doc=JSON.parse(text)
  if(doc.formatVersion!==2)throw Error('対応形式は tcd v2 です。')
  if(!Array.isArray(doc.signals)||doc.signals.length>10000)throw Error('信号一覧が不正です。')
  const signals=[], unsupported=[], ids=new Set()
  let end=1, count=0
  for(const s of doc.signals){
    if(!s||typeof s.id!=='string'||!s.id||s.id.length>256||ids.has(s.id))
      throw Error('信号 ID が不正または重複しています。')
    ids.add(s.id)
    if(!['binary','bus','state'].includes(s.type)){
      unsupported.push(s.id);continue
    }
    if(!Array.isArray(s.values))throw Error('変化点が不正です。')
    count+=s.values.length
    if(count>100000)throw Error('変化点が上限を超えています。')
    let previous=-1
    const changes=s.values.map(({start,value})=>{
      if(!Number.isSafeInteger(start)||start<=previous||start<0||start>=Number.MAX_SAFE_INTEGER)
        throw Error('変化点の時刻が不正です。')
      if(typeof value!=='string'&&(typeof value!=='number'||!Number.isFinite(value)))throw Error('信号値が不正です。')
      const v=String(value)
      if(v.length>256||s.type==='binary'&&!/^[01xz]$/i.test(v))throw Error('信号値が不正です。')
      previous=start;end=Math.max(end,start+1)
      return [String(start),v]
    })
    signals.push({id:s.id,name:String(s.name||s.id).slice(0,256),type:s.type,changes})
  }
  const timelineEnd=doc.timeline?.end
  if(timelineEnd!==undefined){
    if(!Number.isSafeInteger(timelineEnd)||timelineEnd<end)throw Error('チャートの終了時刻が不正です。')
    end=timelineEnd
  }
  return {signals,unsupported,end}
}

// Return only transitions in the requested source-time window.
export function timingWindow(signal,start,end,limit=5000){
  if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start<0||end<start||!Number.isSafeInteger(limit)||limit<1)
    throw Error('表示区間が不正です。')
  const changes=signal.changes
  let lo=0,hi=changes.length
  while(lo<hi){const mid=(lo+hi)>>>1;if(Number(changes[mid][0])<start)lo=mid+1;else hi=mid}
  const initial=lo?changes[lo-1][1]:null, visible=[]
  while(lo<changes.length&&Number(changes[lo][0])<=end&&visible.length<limit)visible.push(changes[lo++])
  const validBefore=lo<changes.length&&Number(changes[lo][0])<=end?changes[lo][0]:null
  return {...signal,initial,changes:visible,validBefore}
}
