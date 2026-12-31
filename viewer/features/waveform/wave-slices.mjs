import {yieldToEventLoop} from '../../services/cooperative-yield.mjs'

// VCD declarations list bits from left to right, including ascending ranges.
export function declaredRange(name,width){
  if(!Number.isInteger(width)||width<1||width>65536)return null
  const match=/\[(-?\d{1,9})(?::(-?\d{1,9}))?\]$/.exec(String(name))
  if(!match)return {left:width-1,right:0}
  const left=Number(match[1]), right=match[2]===undefined?left:Number(match[2])
  return Math.abs(left-right)+1===width?{left,right}:null
}

export function parseWaveSlice(text,range){
  if(!range)return null
  const match=/^\[\s*(-?\d{1,9})\s*(?::\s*(-?\d{1,9})\s*)?\]$/.exec(String(text).trim())
  if(!match)return null
  const left=Number(match[1]), right=match[2]===undefined?left:Number(match[2])
  const direction=range.left>=range.right?1:-1
  const first=(range.left-left)*direction, last=(range.left-right)*direction
  if(first<0||last<first||last>Math.abs(range.left-range.right)||last-first+1>1024)return null
  return {first,length:last-first+1,label:'['+left+(left===right?'':':'+right)+']'}
}

// Avoid padding a potentially 65,536-bit vector just to extract a few bits.
export function sliceWaveValue(value,width,slice){
  if(value==null)return null
  const bits=String(value).toLowerCase()
  if(!/^[01xz]+$/.test(bits)||bits.length>width||!slice)return null
  const padding=width-bits.length, end=slice.first+slice.length
  const fill=/^[xz]/.test(bits)?bits[0]:'0'
  return fill.repeat(Math.max(0,Math.min(end,padding)-slice.first))+
    bits.slice(Math.max(0,slice.first-padding),Math.max(0,end-padding))
}

// A signed display of a slice uses the slice's own most significant bit.
// Keep the declaration width and selected indices visible to avoid confusing
// that interpretation with the signed value of the complete bus.
export function waveSliceDescription(signal,radix){
  if(!signal?.sliceInfo)return ''
  const {label,sourceWidth}=signal.sliceInfo
  return ' · 元バス '+sourceWidth+' bit / 範囲 '+label+
    (radix==='signed'?' · 符号は範囲の最上位ビット基準':'')
}

// Signals are immutable within an API response. Reuse projections when the
// display order or another lane changes, and release them with the response.
const sliceProjections=new WeakMap()
const projectionLRU=new Map()
const projectionLimit=250000
const projectionByteLimit=16*1024*1024
let cachedTransitions=0
let cachedBytes=0

function rememberProjection(recent,entry){
  const weight=Math.max(1,entry.signal.changes.length)
  const bytes=weight*(48+2*entry.signal.width)
  // Very large projections remain usable without retaining another copy.
  if(weight>projectionLimit||bytes>projectionByteLimit)return
  while(projectionLRU.size&&(cachedTransitions+weight>projectionLimit||cachedBytes+bytes>projectionByteLimit||projectionLRU.size>=64)){
    const [old,record]=projectionLRU.entries().next().value
    projectionLRU.delete(old);cachedTransitions-=record.weight;cachedBytes-=record.bytes
    const index=record.recent.indexOf(old)
    if(index!==-1)record.recent.splice(index,1)
  }
  recent.unshift(entry)
  projectionLRU.set(entry,{recent,weight,bytes});cachedTransitions+=weight;cachedBytes+=bytes
  if(recent.length>2){
    const old=recent.pop(), record=projectionLRU.get(old)
    if(record){projectionLRU.delete(old);cachedTransitions-=record.weight;cachedBytes-=record.bytes}
  }
}

function* projectionSteps(wave,slices){
  if(!wave||!slices.size)return wave
  const signals=[]
  for(const signal of wave.signals){
    const slice=slices.get(signal.id)
    if(!slice){signals.push(signal);continue}
    let recent=sliceProjections.get(signal)
    if(!recent){recent=[];sliceProjections.set(signal,recent)}
    const key=JSON.stringify([slice.first,slice.length,slice.label])
    const hit=recent.findIndex(entry=>entry.key===key)
    if(hit!==-1){
      const [entry]=recent.splice(hit,1)
      recent.unshift(entry)
      const record=projectionLRU.get(entry)
      if(record){projectionLRU.delete(entry);projectionLRU.set(entry,record)}
      signals.push(entry.signal);continue
    }
    const value=v=>sliceWaveValue(v,signal.width,slice)
    const initial=value(signal.initial), changes=[]
    let previous=initial
    let processed=0
    for(const [tick,raw] of signal.changes){
      if(++processed===4096){processed=0;yield}
      const next=value(raw)
      if(next!==previous){changes.push([tick,next]);previous=next}
    }
    const projected={...signal,name:signal.name.replace(/\[-?\d+(?::-?\d+)?\]$/,'')+slice.label,
      width:slice.length,sliceInfo:{label:slice.label,sourceWidth:signal.width},initial,changes}
    rememberProjection(recent,{key,signal:projected})
    signals.push(projected)
  }
  return {...wave,signals}
}

export function projectWaveSlices(wave,slices){
  const steps=projectionSteps(wave,slices)
  let step
  do{step=steps.next()}while(!step.done)
  return step.value
}

// Large buses can contain millions of transitions. Yield between bounded
// chunks and discard unfinished projections when the view changes.
export async function projectWaveSlicesAsync(wave,slices,signal){
  const steps=projectionSteps(wave,slices)
  await yieldToEventLoop()
  while(!signal?.aborted){
    const step=steps.next()
    if(step.done)return step.value
    await yieldToEventLoop()
  }
  steps.return()
  return null
}

// Display order is independent of VCD declaration order and signal identity.
export function orderWaveSignals(wave,ids){
  if(!wave)return wave
  const positions=new Map([...ids].map((id,index)=>[id,index]))
  return {...wave,signals:[...wave.signals].sort((a,b)=>(positions.get(a.id)??Infinity)-(positions.get(b.id)??Infinity))}
}
