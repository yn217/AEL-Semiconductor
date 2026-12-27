// All coordinates are integer VCD ticks. Preserve precision beyond Number.MAX_SAFE_INTEGER.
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
