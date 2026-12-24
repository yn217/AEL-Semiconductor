import {signalEvents} from '../features/waveform/waveform-values.mjs'

// Signal objects belong to a single immutable API response. Retain only the
// most recent viewport per signal and allow discarded responses to be collected.
export function createWaveRenderCache(){
  const entries=new WeakMap()
  return (signal,start,end,width)=>{
    let entry=entries.get(signal)
    if(!entry||entry.start!==start||entry.end!==end){
      entry={start,end,events:signalEvents(signal,start,end),width:null,buckets:null}
      entries.set(signal,entry)
    }
    if(entry.width!==width){
      entry.width=width
      entry.buckets=entry.events.length>width+12?wavePixels(entry.events,start,end,width):null
    }
    return entry
  }
}

// Summarize transitions sharing a screen pixel. Times remain integer ticks.
export function wavePixels(events,start,end,width){
  if(end<=start||width<1)return []
  const pixels=Math.floor(width), span=end-start, buckets=[]
  let previous=events[0]?.[1]??null
  const less=(a,b)=>a.length!==b.length?a.length<b.length:a<b
  function include(bucket,value){
    if(typeof value!=='string'||!/^[01]+$/.test(value)){bucket.unknown=true;return}
    // Compare unsigned binary strings before converting the extrema. Wide
    // vectors can have thousands of bits and thousands of transitions.
    const bits=value.replace(/^0+(?=.)/,'')
    if(bucket.min===null||less(bits,bucket.min))bucket.min=bits
    if(bucket.max===null||less(bucket.max,bits))bucket.max=bits
  }
  for(let i=1;i<events.length-1;i++){
    const [time,value]=events[i], tick=BigInt(time)
    if(tick<start){previous=value;continue}
    if(tick>end)break
    if(value===previous)continue
    const x=Math.min(pixels-1,Number((tick-start)*BigInt(pixels)/span))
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
