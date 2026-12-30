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

// Signals are immutable within an API response. Reuse projections when the
// display order or another lane changes, and release them with the response.
const sliceProjections=new WeakMap()

export function projectWaveSlices(wave,slices){
  if(!wave||!slices.size)return wave
  return {...wave,signals:wave.signals.map(signal=>{
    const slice=slices.get(signal.id)
    if(!slice)return signal
    let recent=sliceProjections.get(signal)
    if(!recent){recent=[];sliceProjections.set(signal,recent)}
    const key=JSON.stringify([slice.first,slice.length,slice.label])
    const hit=recent.findIndex(entry=>entry.key===key)
    if(hit!==-1){
      const [entry]=recent.splice(hit,1)
      recent.unshift(entry)
      return entry.signal
    }
    const value=v=>sliceWaveValue(v,signal.width,slice)
    const initial=value(signal.initial), changes=[]
    let previous=initial
    for(const [tick,raw] of signal.changes){
      const next=value(raw)
      if(next!==previous){changes.push([tick,next]);previous=next}
    }
    const projected={...signal,name:signal.name.replace(/\[-?\d+(?::-?\d+)?\]$/,'')+slice.label,
      width:slice.length,initial,changes}
    recent.unshift({key,signal:projected})
    if(recent.length>2)recent.pop()
    return projected
  })}
}

// Display order is independent of VCD declaration order and signal identity.
export function orderWaveSignals(wave,ids){
  if(!wave)return wave
  const positions=new Map([...ids].map((id,index)=>[id,index]))
  return {...wave,signals:[...wave.signals].sort((a,b)=>(positions.get(a.id)??Infinity)-(positions.get(b.id)??Infinity))}
}
