import {signalEventWindow} from '../features/waveform/waveform-values.mjs'

// Signal objects belong to a single immutable API response. Retain only the
// most recent viewport per signal and allow discarded responses to be collected.
export function createWaveRenderCache(){
  const entries=new WeakMap()
  return (signal,start,end,width)=>{
    let entry=entries.get(signal)
    if(!entry||entry.start!==start||entry.end!==end){
      entry={start,end,window:signalEventWindow(signal,start,end),events:null,width:null,buckets:null}
      entries.set(signal,entry)
    }
    if(entry.width!==width){
      entry.width=width
      if(entry.window.count+2>width+12){
        // Dense traces need only the initial value and pixel summaries.
        // Stream transitions directly from the source instead of retaining
        // an array containing every transition in the viewport.
        if(!entry.events||entry.events.length!==1)entry.events=[[String(start),entry.window.initial]]
        entry.buckets=aggregatePixels(entry.window.initial,entry.window.transitions(),start,end,width)
      }else{
        if(entry.buckets!==null||!entry.events||entry.events.length===1){
          entry.events=[[String(start),entry.window.initial],...entry.window.transitions(),[String(end),null]]
        }
        entry.buckets=null
      }
    }
    return entry
  }
}

// Summarize transitions sharing a screen pixel. Times remain integer ticks.
export function wavePixels(events,start,end,width){
  function* transitions(){for(let i=1;i<events.length-1;i++)yield events[i]}
  return aggregatePixels(events[0]?.[1]??null,transitions(),start,end,width)
}

function aggregatePixels(initial,transitions,start,end,width){
  if(end<=start||width<1)return []
  const pixels=Math.floor(width), pixelScale=BigInt(pixels), span=end-start, buckets=[]
  let previous=initial
  const less=(a,b)=>a.length!==b.length?a.length<b.length:a<b
  // Repeated bus values are common in dense traces. Bound the cache by
  // both entry count and value length so wide vectors cannot retain large data.
  const normalized=new Map()
  function binaryBits(value){
    if(typeof value!=='string')return null
    if(normalized.has(value))return normalized.get(value)
    const bits=/^[01]+$/.test(value)?value.replace(/^0+(?=.)/,''):null
    if(value.length<=256&&normalized.size<64)normalized.set(value,bits)
    return bits
  }
  function include(bucket,value){
    const bits=binaryBits(value)
    if(bits===null){bucket.unknown=true;return}
    // Compare unsigned binary strings before converting the extrema. Wide
    // vectors can have thousands of bits and thousands of transitions.
    if(bucket.min===null||less(bits,bucket.min))bucket.min=bits
    if(bucket.max===null||less(bucket.max,bits))bucket.max=bits
  }
  for(const [time,value] of transitions){
    const tick=BigInt(time)
    if(tick<start){previous=value;continue}
    if(tick>end)break
    if(value===previous)continue
    const x=Math.min(pixels-1,Number((tick-start)*pixelScale/span))
    let bucket=buckets[buckets.length-1]
    if(!bucket||bucket.x!==x){
      bucket={x,count:0,first:previous,last:previous,min:null,max:null,unknown:false}
      include(bucket,previous);buckets.push(bucket)
    }
    bucket.count++;include(bucket,value)
    bucket.last=value;previous=value
  }
  for(const bucket of buckets){
    if(bucket.min!==null)bucket.min=BigInt('0b'+bucket.min)
    if(bucket.max!==null)bucket.max=BigInt('0b'+bucket.max)
  }
  return buckets
}
