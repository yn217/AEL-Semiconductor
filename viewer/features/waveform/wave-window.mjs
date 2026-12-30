// All coordinates are integer VCD ticks. Preserve precision beyond Number.MAX_SAFE_INTEGER.
export function failureWaveWindow(context,runs,last){
  if(!context||!runs?.some(r=>r.runId===context.runId&&r.profileId===context.profileId))
    return {status:'run-unconfirmed'}
  if(!Number.isSafeInteger(context.tick)||context.tick<0||BigInt(context.tick)>last)
    return {status:'time-unconfirmed'}
  const tick=BigInt(context.tick),range=context.range
  const valid=range&&range.runId===context.runId&&Number.isSafeInteger(range.start)&&Number.isSafeInteger(range.end)&&
    range.start>=0&&range.start<=context.tick&&range.end>=context.tick
  const start=valid?BigInt(range.start):tick>10n?tick-10n:0n
  const end=valid?BigInt(range.end):tick+10n
  return {status:'ok',tick,start,end:end>last?last:end}
}

export function waveTickAt(x,label,width,start,end){
  if(end<start||width<=label+12)return start
  const fraction=Math.max(0,Math.min(1000000,Math.round((x-label)/(width-label-12)*1000000)))
  return start+(end-start)*BigInt(fraction)/1000000n
}

export function waveLaneAt(y,top,lane,count){
  if(!Number.isFinite(y)||lane<=0||y<top)return null
  const index=Math.floor((y-top)/lane)
  return index<count?index:null
}

export function moveWindow(start,end,last,direction){
  if(start<0n||end<start||last<end||![-1,1].includes(direction))throw RangeError('Invalid window')
  const span=end-start, step=span||1n
  const next=direction<0?(start>step?start-step:0n):
    (start+step+span>last?last-span:start+step)
  return [next,next+span]
}

export function zoomWindow(start,end,last,anchor=null){
  if(start<0n||end<start||last<end)throw RangeError('Invalid window')
  if(end-start<2n)return [start,end]
  const center=anchor!==null&&anchor>=start&&anchor<=end?anchor:(start+end)/2n
  const half=(end-start)/4n||1n
  return [center-half>start?center-half:start,center+half<end?center+half:end]
}

// Keep the canvas backing store proportional to the visible lanes. Coordinates
// remain in the full surface's coordinate system for overlays and hit testing.
export function waveLaneViewport(scrollTop,viewportHeight,count,top=26,lane=42,overscan=3){
  if(!Number.isFinite(scrollTop)||!Number.isFinite(viewportHeight)||viewportHeight<0||
      !Number.isSafeInteger(count)||count<0||!Number.isFinite(top)||top<0||
      !Number.isFinite(lane)||lane<=0||!Number.isSafeInteger(overscan)||overscan<0)throw RangeError('Invalid viewport')
  const height=Math.max(70,top+count*lane)
  const scroll=Math.max(0,Math.min(scrollTop,height))
  const first=Math.min(count,Math.max(0,Math.floor((scroll-top)/lane)-overscan))
  const last=Math.min(count,Math.max(first,Math.ceil((scroll+viewportHeight-top)/lane)+overscan))
  const y=first===0?0:top+first*lane
  const bottom=last===count?height:top+last*lane
  return {first,last,top:y,bottom,height,count}
}
