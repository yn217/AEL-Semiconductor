// Session-local annotations on the chart's source-time axis.
export function createTimingMarkers(limit=32){
  const markers=new Map()
  let next=1
  return {
    add(time,label,end){
      if(!Number.isFinite(time)||time<0||time>end||!Number.isSafeInteger(time*2)||
          typeof label!=='string'||!label.trim()||label.trim().length>64||markers.size>=limit)return null
      const item={id:next++,time,label:label.trim()};markers.set(item.id,item);return item
    },
    remove(id){return markers.delete(id)},
    clear(){markers.clear();next=1},
    list(){return [...markers.values()].sort((a,b)=>a.time-b.time||a.id-b.id)}
  }
}

// Read-only projection of the Timing Chart Editor's v2 source-time values.
// This does not infer a clock domain, RTL identity, or simulation provenance.
export function parseTimingChart(text){
  const doc=JSON.parse(text)
  if(doc.formatVersion!==2)throw Error('対応形式は tcd v2 です。')
  if(!Array.isArray(doc.signals)||doc.signals.length>10000)throw Error('信号一覧が不正です。')
  const signals=[], unsupported=[], notes=[], ids=new Set()
  let end=1, clockEnd=1, count=0
  for(const s of doc.signals){
    if(!s||typeof s.id!=='string'||!s.id||s.id.length>256||ids.has(s.id))
      throw Error('信号 ID が不正または重複しています。')
    ids.add(s.id)
    if(s.type==='commentRow'){
      notes.push({id:s.id,name:String(s.title||s.name||s.id).slice(0,256),text:String(s.body||'').slice(0,2000)})
      continue
    }
    const source=s.source&&typeof s.source.signalName==='string'&&
      /^[A-Za-z_][A-Za-z0-9_$]*$/.test(s.source.signalName)?s.source.signalName:null
    if(s.type==='clock'){
      const g=s.generator, enable=s.enable||[], suppressed=g?.suppressedPeriods||[]
      const inactive=g?.polarity==='positive'?0:1
      if(!g||!['positive','negative'].includes(g.polarity)||!Number.isSafeInteger(g.start)||g.start<0||
          !Number.isSafeInteger(g.period)||g.period<1||!Number.isSafeInteger(g.start+g.period)||
          g.start%g.period!==0||!Number.isFinite(g.phase)||g.phase<0||
          !Number.isInteger(g.phase*2)||!Number.isSafeInteger(Math.ceil(g.phase))||
          !Number.isFinite(g.duty)||g.duty<=0||g.duty>=1||!Number.isInteger(g.period*g.duty*2)||
          g.initial!==inactive||!Array.isArray(enable)||!Array.isArray(suppressed)||
          suppressed.some(n=>!Number.isSafeInteger(n)||n<0)){
        unsupported.push(s.id);continue
      }
      let last=-1
      const gates=enable.map(v=>{
        if(!Number.isSafeInteger(v.start)||v.start<=last||v.start<0||v.start%g.period!==0||
            !['0','1','true','false','high','low'].includes(String(v.value).toLowerCase()))
          throw Error('時計の有効条件が不正です。')
        last=v.start
        return [v.start,['1','true','high'].includes(String(v.value).toLowerCase())]
      })
      count+=gates.length+suppressed.length
      if(count>100000)throw Error('変化点が上限を超えています。')
      signals.push({id:s.id,name:String(s.name||s.id).slice(0,256),source,type:'clock',
        clock:{...g,gates,enabledStarts:gates.filter(([,enabled])=>enabled).map(([start])=>start),
          suppressed:new Set(suppressed)}})
      end=Math.max(end,g.start+1)
      clockEnd=Math.max(clockEnd,g.start+g.period)
      continue
    }
    if(!['binary','bus','state','logic','event','pulse'].includes(s.type)){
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
      if(v.length>256||['binary','logic','pulse'].includes(s.type)&&!/^[01xz]$/i.test(v))throw Error('信号値が不正です。')
      previous=start;end=Math.max(end,start+1)
      return [String(start),v]
    })
    signals.push({id:s.id,name:String(s.name||s.id).slice(0,256),source,type:s.type,changes})
  }
  const timelineEnd=doc.timeline?.end
  if(timelineEnd!==undefined){
    if(!Number.isSafeInteger(timelineEnd)||timelineEnd<end)throw Error('チャートの終了時刻が不正です。')
    end=timelineEnd
  }else end=Math.max(end,clockEnd)
  return {signals,unsupported,notes,end}
}

// Cached indexes for immutable parsed signals. Density is a display summary,
// never a substitute for the exact transitions used by the cursor.
const densityIndexes=new WeakMap()
export function timingDensity(signal,start,end,pixels){
  if(signal.clock||!Array.isArray(signal.changes)||!Number.isSafeInteger(start)||
     !Number.isSafeInteger(end)||start<0||end<=start||!Number.isSafeInteger(pixels)||pixels<1||pixels>4096)
    throw Error('密度表示の区間が不正です。')
  let index=densityIndexes.get(signal)
  if(!index){
    const x=new Uint32Array(signal.changes.length+1),z=new Uint32Array(x.length)
    for(let i=0;i<signal.changes.length;i++){
      const value=signal.changes[i][1],logic=/^[01xz]+$/i.test(value)
      x[i+1]=x[i]+Number(logic&&/x/i.test(value))
      z[i+1]=z[i]+Number(logic&&/z/i.test(value))
    }
    index={x,z};densityIndexes.set(signal,index)
  }
  const changes=signal.changes
  function lower(time,inclusive=false){
    let lo=0,hi=changes.length
    while(lo<hi){
      const mid=Math.floor((lo+hi)/2),t=Number(changes[mid][0])
      if(t<time||inclusive&&t===time)lo=mid+1
      else hi=mid
    }
    return lo
  }
  const buckets=[]
  let first=lower(start)
  for(let pixel=0;pixel<pixels;pixel++){
    const boundary=start+(end-start)*((pixel+1)/pixels)
    const last=lower(boundary,pixel===pixels-1)
    if(last>first)buckets.push({pixel,count:last-first,
      before:first?changes[first-1][1]:null,after:changes[last-1][1],
      hasX:index.x[last]>index.x[first],hasZ:index.z[last]>index.z[first]})
    first=last
  }
  return buckets
}

// Clock edges lie on half ticks. Skip directly to the next occupied pixel
// using the clock's gate/suppression index, without expanding clock periods.
export function timingClockDensity(signal,start,end,pixels){
  if(!signal.clock||!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||
     start<0||end<=start||!Number.isSafeInteger(pixels)||pixels<1||pixels>4096)
    throw Error('密度表示の区間が不正です。')
  const atStart=timingWindow(signal,start,start,4).changes.length>0
  let edge=atStart?start:timingAdjacentChange(signal,start,1)
  const buckets=[]
  for(let pixel=0;pixel<pixels&&edge!==null&&edge<=end;pixel++){
    const right=pixel===pixels-1?end:start+(end-start)*((pixel+1)/pixels)
    if(edge>right||edge===right&&pixel!==pixels-1)continue
    buckets.push(pixel)
    if(pixel===pixels-1)break
    // Find the first half-tick edge at or after the next pixel boundary.
    const previous=Math.ceil(right*2)/2-.5
    edge=timingAdjacentChange(signal,Math.max(0,previous),1)
  }
  return buckets
}

// Return only transitions in the requested source-time window.
export function timingWindow(signal,start,end,limit=5000){
  if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start<0||end<start||!Number.isSafeInteger(limit)||limit<1)
    throw Error('表示区間が不正です。')
  if(signal.clock)return clockWindow(signal,start,end,limit)
  const changes=signal.changes
  let lo=0,hi=changes.length
  while(lo<hi){const mid=(lo+hi)>>>1;if(Number(changes[mid][0])<start)lo=mid+1;else hi=mid}
  const initial=signal.type==='event'?null:lo?changes[lo-1][1]:null, visible=[]
  while(lo<changes.length&&Number(changes[lo][0])<=end&&visible.length<limit)visible.push(changes[lo++])
  const validBefore=lo<changes.length&&Number(changes[lo][0])<=end?changes[lo][0]:null
  return {...signal,initial,changes:visible,validBefore}
}

export function timingValueAt(signal,time){
  if(!Number.isFinite(time)||time<0||time>Number.MAX_SAFE_INTEGER)throw Error('時刻が不正です。')
  const window=timingWindow(signal,Math.floor(time),Math.ceil(time),10)
  let value=window.initial
  for(const [t,v] of window.changes)if(signal.type==='event'?Number(t)===time:Number(t)<=time)value=v
  return value
}

// Find a transition strictly before or after the cursor without expanding clocks.
export function timingAdjacentChange(signal,time,direction){
  if(!Number.isFinite(time)||time<0||time>Number.MAX_SAFE_INTEGER||![1,-1].includes(direction))
    throw Error('カーソルまたは方向が不正です。')
  if(!signal.clock){
    const changes=signal.changes
    let lo=0,hi=changes.length
    while(lo<hi){
      const mid=Math.floor((lo+hi)/2),t=Number(changes[mid][0])
      if(t<time||direction===1&&t===time)lo=mid+1;else hi=mid
    }
    return direction===1?(lo<changes.length?Number(changes[lo][0]):null):
      (lo>0?Number(changes[lo-1][0]):null)
  }
  const {start,period,duty,phase,gates,suppressed}=signal.clock
  let slot=Math.floor((time+phase-start)/period)
  if(direction===1)slot=Math.max(0,slot)
  for(let attempts=0;slot>=0&&attempts<=suppressed.size+gates.length+2;attempts++){
    const base=start+slot*period
    if(!Number.isSafeInteger(base))return null
    let lo=0,hi=gates.length
    while(lo<hi){const mid=Math.floor((lo+hi)/2);if(gates[mid][0]<=base)lo=mid+1;else hi=mid}
    if(lo&&!gates[lo-1][1]){
      if(direction===1){if(lo===gates.length)return null;slot=(gates[lo][0]-start)/period}
      else {slot=(gates[lo-1][0]-start)/period-1}
      continue
    }
    if(!suppressed.has(slot)){
      const edges=[base-phase,base+period*duty-phase]
      if(direction===-1)edges.reverse()
      for(const edge of edges)if(edge>=0&&Number.isFinite(edge)&&
        (direction===1?edge>time:edge<time))return edge
    }
    slot+=direction
  }
  return null
}

// The editor passes phase to WaveDrom in source-time cycles. Positive phase
// advances the displayed lane. Gate and suppression decisions use the
// original slot before the visual shift is applied.
function clockWindow(signal,start,end,limit){
  const {start:origin,period,duty,initial,polarity,phase,gates,enabledStarts,suppressed}=signal.clock
  if(!Number.isSafeInteger(Math.ceil(end+phase)))throw Error('時計の表示時刻が上限を超えています。')
  const from=start+phase, until=end+phase
  const active=polarity==='positive'?'1':'0', inactive=String(initial)
  function gateIndex(slot){
    let lo=0,hi=gates.length
    while(lo<hi){const mid=(lo+hi)>>>1;if(gates[mid][0]<=slot)lo=mid+1;else hi=mid}
    return lo
  }
  function enabled(slot){const index=gateIndex(slot);return index?gates[index-1][1]:true}
  function at(t){
    if(t<origin)return inactive
    const slot=Math.floor((t-origin)/period), base=origin+slot*period
    return enabled(base)&&!suppressed.has(slot)&&t<base+period*duty?active:inactive
  }
  const initialValue=at(from), changes=[]
  let slot=Math.max(0,Math.floor((from-origin)/period)), scanned=0, validBefore=null
  for(let base=origin+slot*period;base<=until;){
    if(!enabled(base)){
      // Disabled clocks have no transitions. Jump directly to the next
      // enabling gate even when the requested window spans billions of slots.
      let lo=0,hi=enabledStarts.length
      while(lo<hi){const mid=Math.floor((lo+hi)/2);if(enabledStarts[mid]<=base)lo=mid+1;else hi=mid}
      if(lo===enabledStarts.length||enabledStarts[lo]>until)break
      slot=(enabledStarts[lo]-origin)/period
      base=enabledStarts[lo]
      continue
    }
    if(scanned++>=limit){validBefore=String(Math.max(start,base-phase));break}
    if(!suppressed.has(slot)){
      for(const t of [base,base+period*duty]){
        if(t<from||t>until)continue
        if(changes.length>=limit){validBefore=String(t-phase);break}
        changes.push([String(t-phase),at(t)])
      }
    }
    if(validBefore!==null)break
    base=origin+(++slot)*period
  }
  return {...signal,initial:initialValue,changes,validBefore}
}
