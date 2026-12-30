import {signalEventWindow} from '../features/waveform/waveform-values.mjs'
import {yieldToEventLoop} from '../services/cooperative-yield.mjs'

// Signal objects belong to a single immutable API response. Keep a small LRU
// of viewports so reversing a pan does not rescan a dense trace.
export function createWaveRenderCache(){
  const entries=new WeakMap()
  // Keep only live jobs strongly referenced. Limit concurrent reductions so a
  // dense viewport cannot monopolize the event loop with one job per lane.
  const pending=new Map()
  const concurrency=4
  let running=0
  const blockCaches=new WeakMap()
  // Bound summaries across all visible signals, including long-lived traces.
  // Tokens hold only the per-signal map, never the signal or its transition array.
  const summaryLRU=new Map(), summaryLimit=16384
  function* indexedTransitions(signal,window,start,end,width){
    let cache=blockCaches.get(signal)
    if(!cache){cache=new Map();blockCaches.set(signal,cache)}
    const changes=signal.changes, pixels=BigInt(Math.max(1,Math.floor(width))), span=end-start
    const blockSize=window.count/Number(pixels)<512?32:256
    const pixel=t=>Math.min(Number(pixels)-1,Number((BigInt(t)-start)*pixels/span))
    for(let i=window.firstIndex;i<window.lastIndex;){
      if(i%blockSize===0&&i+blockSize<=window.lastIndex&&
          pixel(changes[i][0])===pixel(changes[i+blockSize-1][0])){
        const key=blockSize+':'+i
        let summary=cache.get(key)
        if(!cache.has(key)){
          const initial=i?changes[i-1][1]:signal.initial
          summary=scalarBlock(changes,i,blockSize,initial)
          if(summary===undefined){
            function* block(){for(let j=i;j<i+blockSize;j++)yield changes[j]}
            const first=BigInt(changes[i][0]), last=BigInt(changes[i+blockSize-1][0])
            summary=aggregatePixels(initial,block(),first,last>first?last:first+1n,1)[0]||null
          }
          const token={cache,key,summary}
          cache.set(key,token)
          summaryLRU.set(token,true)
          if(summaryLRU.size>summaryLimit){
            const oldest=summaryLRU.keys().next().value
            oldest.cache.delete(oldest.key);summaryLRU.delete(oldest)
          }
        }else{
          const token=cache.get(key)
          summaryLRU.delete(token);summaryLRU.set(token,true)
          summary=token.summary
        }
        if(summary)yield {tick:changes[i][0],summary}
        i+=blockSize
      }else yield changes[i++]
    }
    if(window.cutoffEvent)yield [String(signal.validBefore),null]
  }
  function render(signal,start,end,width){
    let recent=entries.get(signal)
    if(!recent){recent=[];entries.set(signal,recent)}
    const hit=recent.findIndex(e=>e.start===start&&e.end===end&&e.width===width)
    if(hit!==-1){
      const [entry]=recent.splice(hit,1);recent.unshift(entry);return entry
    }
    const previous=recent.find(e=>e.start===start&&e.end===end)
    const window=previous?.window||signalEventWindow(signal,start,end)
    const dense=window.count+2>width+12
    const entry={start,end,width,window,events:dense?(previous?.events.length===1?previous.events:[[String(start),window.initial]]):
      [[String(start),window.initial],...window.transitions(),[String(end),null]],
      buckets:dense?aggregatePixels(window.initial,spanTransitions(),start,end,width):null}
    function* spanTransitions(){
      if(end<=start||width<1)return
      yield* indexedTransitions(signal,window,start,end,width)
    }
    recent.unshift(entry)
    if(recent.length>3)recent.pop()
    return entry
  }
  // Dense first-time windows are reduced cooperatively. A newer viewport
  // supersedes the old job without publishing its partial buckets.
  function pump(){
    for(const [signal,job] of pending){
      if(running>=concurrency)break
      if(job.started)continue
      job.started=true;running++
      prepare(signal,job).catch(()=>{
        if(pending.get(signal)===job){pending.delete(signal);job.onReady?.(true)}
      }).finally(()=>{running--;pump()})
    }
  }
  async function prepare(signal,job){
    const {start,end,width,window,onReady}=job
    const work=aggregatePixelSteps(window.initial,indexedTransitions(signal,window,start,end,width),start,end,width)
    await yieldToEventLoop()
    let step
    do{
      if(pending.get(signal)!==job)return
      step=work.next()
      if(!step.done)await yieldToEventLoop()
    }while(!step.done)
    if(pending.get(signal)!==job)return
    let cache=entries.get(signal)
    if(!cache){cache=[];entries.set(signal,cache)}
    cache.unshift({start,end,width,window,events:[[String(start),window.initial]],buckets:step.value})
    if(cache.length>3)cache.pop()
    pending.delete(signal);onReady?.()
  }
  // Scrolling or closing the viewer makes offscreen reductions unnecessary.
  // Running jobs observe cancellation at their next cooperative yield.
  render.retainVisible=signals=>{
    const visible=new Set(signals)
    for(const signal of pending.keys())if(!visible.has(signal))pending.delete(signal)
  }
  render.tryRender=(signal,start,end,width,onReady)=>{
    const old=pending.get(signal)
    if(old&&(old.start!==start||old.end!==end||old.width!==width))pending.delete(signal)
    const recent=entries.get(signal)||[]
    if(recent.some(e=>e.start===start&&e.end===end&&e.width===width))return render(signal,start,end,width)
    const window=signalEventWindow(signal,start,end)
    if(window.count<=8192||end<=start||width<1)return render(signal,start,end,width)
    if(pending.has(signal))return null
    const job={start,end,width,window,onReady,started:false};pending.set(signal,job)
    pump()
    return null
  }
  return render
}

// Scalar clocks and control signals dominate large traces. Summarize them
// without allocating a pixel aggregator for each block. Wide buses use the
// general path so their exact extrema and unknown values are retained.
function scalarBlock(changes,start,count,initial){
  const scalar=v=>v===null||typeof v==='string'&&v.length===1
  if(!scalar(initial))return undefined
  let previous=initial,first,transitions=0,zero=false,one=false,unknown=false
  function include(value){if(value==='0')zero=true;else if(value==='1')one=true;else unknown=true}
  for(let i=start;i<start+count;i++){
    const value=changes[i][1]
    if(!scalar(value))return undefined
    if(value===previous)continue
    if(!transitions){first=previous;include(previous)}
    transitions++;include(value);previous=value
  }
  if(!transitions)return null
  return {count:transitions,first,last:previous,min:zero?0n:one?1n:null,
    max:one?1n:zero?0n:null,unknown}
}

// Summarize transitions sharing a screen pixel. Times remain integer ticks.
export function wavePixels(events,start,end,width){
  function* transitions(){for(let i=1;i<events.length-1;i++)yield events[i]}
  return aggregatePixels(events[0]?.[1]??null,transitions(),start,end,width)
}

function aggregatePixels(initial,transitions,start,end,width){
  const work=aggregatePixelSteps(initial,transitions,start,end,width)
  let step
  do{step=work.next()}while(!step.done)
  return step.value
}

function* aggregatePixelSteps(initial,transitions,start,end,width){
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
  let processed=0
  for(const item of transitions){
    processed+=Array.isArray(item)?1:256
    if(processed>=2048){processed=0;yield}
    const [time,value]=Array.isArray(item)?item:[item.tick,null]
    const tick=BigInt(time)
    if(tick<start){previous=value;continue}
    if(tick>end)break
    if(!Array.isArray(item)){
      const summary=item.summary
      const x=Math.min(pixels-1,Number((tick-start)*pixelScale/span))
      let bucket=buckets[buckets.length-1]
      if(!bucket||bucket.x!==x){
        bucket={x,count:0,first:summary.first,last:summary.first,min:null,max:null,unknown:false}
        include(bucket,summary.first);buckets.push(bucket)
      }
      bucket.count+=summary.count;bucket.last=summary.last;previous=summary.last
      if(summary.unknown)bucket.unknown=true
      if(summary.min!==null)include(bucket,summary.min.toString(2))
      if(summary.max!==null)include(bucket,summary.max.toString(2))
      continue
    }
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
