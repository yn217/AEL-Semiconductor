// VCD changes are ordered by tick. Select the last change at or before the cursor.
export function valueAt(signal,tick) {
  if(signal.validBefore!=null&&tick>=BigInt(signal.validBefore))return null
  const changes=signal.changes
  let lo=0,hi=changes.length
  while(lo<hi) {
    const mid=Math.floor((lo+hi)/2)
    if(BigInt(changes[mid][0])<=tick)lo=mid+1
    else hi=mid
  }
  return lo?changes[lo-1][1]:signal.initial
}

// Cursor motion usually stays within the same sparse transition interval.
// Cache that interval per immutable response signal; jumps still use binary
// search and never walk transitions from the beginning of a trace.
export function createWaveCursorReader(){
  const intervals=new WeakMap()
  return (signal,tick)=>{
    const cached=intervals.get(signal)
    if(cached&&(cached.from===null||tick>=cached.from)&&(cached.until===null||tick<cached.until))
      return cached.value
    const cutoff=signal.validBefore==null?null:BigInt(signal.validBefore)
    if(cutoff!==null&&tick>=cutoff){
      intervals.set(signal,{from:cutoff,until:null,value:null})
      return null
    }
    const changes=signal.changes
    let lo=0,hi=changes.length
    // A moving cursor usually crosses just one transition. Check the
    // neighboring interval first, retaining binary search for jumps and
    // duplicate timestamps.
    const next=cached?.next
    if(next!=null&&next<changes.length&&BigInt(changes[next][0])<=tick&&
        (next+1===changes.length||BigInt(changes[next+1][0])>tick)){
      lo=next+1
    }else{
      if(next!=null&&cached.from!==null&&tick>=cached.from)lo=next
      else if(next!=null&&next>0&&tick<BigInt(changes[next-1][0]))hi=next-1
      while(lo<hi){
        const mid=Math.floor((lo+hi)/2)
        if(BigInt(changes[mid][0])<=tick)lo=mid+1
        else hi=mid
      }
    }
    const from=lo?BigInt(changes[lo-1][0]):null
    let until=lo<changes.length?BigInt(changes[lo][0]):null
    if(cutoff!==null&&(until===null||cutoff<until))until=cutoff
    const value=lo?changes[lo-1][1]:signal.initial
    intervals.set(signal,{from,until,value,next:lo})
    return value
  }
}

// Stop drawing at the first omitted event, including when multiple changes
// share the same tick. The remainder of the window is unknown.
export function signalEventWindow(signal,start,end){
  const cutoff=signal.validBefore==null?null:BigInt(signal.validBefore)
  const changes=signal.changes
  let lo=0,hi=changes.length
  // Find the first event in the viewport without walking earlier transitions.
  while(lo<hi){
    const mid=Math.floor((lo+hi)/2)
    if(BigInt(changes[mid][0])<start)lo=mid+1
    else hi=mid
  }
  const first=lo
  hi=changes.length
  while(lo<hi){
    const mid=Math.floor((lo+hi)/2), tick=BigInt(changes[mid][0])
    if(tick<=end&&(cutoff===null||tick<cutoff))lo=mid+1
    else hi=mid
  }
  const last=Math.max(first,lo)
  const initial=cutoff!==null&&start>=cutoff?null:first?changes[first-1][1]:signal.initial
  const cutoffEvent=cutoff!==null&&cutoff>start&&cutoff<=end
  return {initial,firstIndex:first,lastIndex:last,cutoffEvent,count:last-first+Number(cutoffEvent),*transitions(){
    for(let i=first;i<last;i++)yield changes[i]
    if(cutoffEvent)yield [String(cutoff),null]
  }}
}

export function signalEvents(signal,start,end){
  const window=signalEventWindow(signal,start,end)
  const events=[[String(start),window.initial],...window.transitions()]
  events.push([String(end),null])
  return events
}

// The accessible table displays a bounded prefix. Count the rest using the
// window's binary-search bounds without copying every transition.
export function signalEventPreview(signal,start,end,limit=20){
  if(!Number.isSafeInteger(limit)||limit<0)throw RangeError('Invalid preview limit')
  const window=signalEventWindow(signal,start,end), eventCount=window.count+2
  const events=[]
  if(limit>0)events.push([String(start),window.initial])
  if(events.length<limit){
    for(const change of window.transitions()){
      events.push(change)
      if(events.length>=limit)break
    }
  }
  if(events.length<limit)events.push([String(end),null])
  return {events,eventCount}
}

// Find an observed change strictly before or after the cursor.
export function adjacentChange(signals,tick,direction,start,end){
  let best=null
  for(const signal of signals){
    const changes=signal.changes
    const cutoff=signal.validBefore==null?null:BigInt(signal.validBefore)
    const boundary=direction<0&&cutoff!==null&&cutoff<tick?cutoff:tick
    let lo=0,hi=changes.length
    while(lo<hi){
      const mid=Math.floor((lo+hi)/2),time=BigInt(changes[mid][0])
      if(time<boundary||(direction>0&&time===boundary))lo=mid+1
      else hi=mid
    }
    const index=direction>0?lo:lo-1
    if(index<0||index>=changes.length)continue
    const time=BigInt(changes[index][0])
    if(time<start||time>end||(cutoff!==null&&time>=cutoff))continue
    if(best===null||(direction>0?time<best:time>best))best=time
  }
  return best
}
// Times after the recording end are unobserved, so they share the cutoff used for truncated streams.
export function withUnobservedCutoff(wave){
  return {...wave,signals:wave.signals.map(signal=>{
    if(signal.unobservedFrom==null)return signal
    const from=String(signal.unobservedFrom)
    const cutoff=signal.validBefore==null||BigInt(from)<BigInt(signal.validBefore)?from:signal.validBefore
    return {...signal,validBefore:cutoff}
  })}
}

// A bounded overview can stop partway through a tick. Replace only those
// lanes for cursor inspection, never splice point samples into the drawing.
// Build once per immutable overview. Most cursor positions precede every cutoff,
// so the binary search avoids walking all lanes on each pointer movement.
const omittedIndexes=new WeakMap()
export function omittedAtCursor(wave,tick){
  if(!wave.truncated||tick>BigInt(wave.recordEnd??wave.meta.end))return []
  let entries=omittedIndexes.get(wave)
  if(!entries){
    entries=[]
    for(let i=0;i<wave.signals.length;i++){
      const signal=wave.signals[i]
      if(signal.validBefore!=null)entries.push({signal,index:i,start:BigInt(signal.validBefore),
        end:signal.unobservedFrom==null?null:BigInt(signal.unobservedFrom)})
    }
    entries.sort((a,b)=>a.start<b.start?-1:a.start>b.start?1:a.index-b.index)
    omittedIndexes.set(wave,entries)
  }
  let lo=0,hi=entries.length
  while(lo<hi){
    const mid=Math.floor((lo+hi)/2)
    if(entries[mid].start<=tick)lo=mid+1
    else hi=mid
  }
  const matches=[]
  for(let i=0;i<lo;i++){
    const entry=entries[i]
    if(entry.end===null||tick<entry.end)matches.push(entry)
  }
  matches.sort((a,b)=>a.index-b.index)
  return matches.map(entry=>entry.signal)
}

export function cursorPoint(wave,tick,requested,result){
  if(result.state!=='ready'||String(result.start)!==String(tick)||String(result.end)!==String(tick)||
     String(result.recordEnd)!==String(wave.recordEnd)||!Array.isArray(result.signals)||
     result.signals.length!==requested.length)throw Error('カーソルの対象時刻または記録範囲が一致しません。')
  const rows=new Map(result.signals.map(s=>[s.id,s]))
  for(const ref of requested){
    const row=rows.get(ref.id)
    if(!row||row.name!==ref.name||row.width!==ref.width||!Array.isArray(row.changes)||
       row.changes.some(([t])=>String(t)!==String(tick)))throw Error('信号または変化時刻が一致しません。')
  }
  return withUnobservedCutoff({...wave,signals:wave.signals.map(s=>rows.get(s.id)??s)})
}

export function evaluateWaveEdge(signals,clockId,tick,start,end){
  tick=BigInt(tick);start=BigInt(start);end=BigInt(end)
  const clock=signals.find(s=>s.id===clockId)
  if(!clock||tick<=start||tick>end)return {status:'unknown',reason:'prior-unavailable'}
  const at=(s,t)=>valueAt(s,t)
  const before=at(clock,tick-1n),after=at(clock,tick)
  let lo=0,hi=clock.changes.length
  while(lo<hi){
    const mid=Math.floor((lo+hi)/2)
    if(BigInt(clock.changes[mid][0])<tick)lo=mid+1
    else hi=mid
  }
  // Multiple VCD updates at one tick have no established sampling order.
  // Find the upper bound without scanning an arbitrarily large burst.
  let last=lo,upper=clock.changes.length
  while(last<upper){
    const mid=Math.floor((last+upper)/2)
    if(BigInt(clock.changes[mid][0])<=tick)last=mid+1
    else upper=mid
  }
  const changes=last-lo
  if(changes!==1||!['0','1'].includes(before)||!['0','1'].includes(after)||before===after)
    return {status:'unknown',reason:'clock-edge-unverified'}
  return {status:'known',edge:after==='1'?'rise':'fall',region:'unknown',
    values:signals.map(s=>({id:s.id,name:s.name,pre:at(s,tick-1n),post:at(s,tick)}))}
}
