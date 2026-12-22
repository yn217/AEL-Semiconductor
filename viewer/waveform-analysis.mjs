// Pure helpers for waveform analysis GUI (docs/61 9.4). Ticks are BigInt.

export function buildHierarchy(signals){
  const root={name:'',path:'',children:new Map(),signals:[]}
  for(const signal of signals){
    const parts=String(signal.name).split('.')
    let node=root
    for(const part of parts.slice(0,-1)){
      if(!node.children.has(part))node.children.set(part,{name:part,path:(node.path?node.path+'.':'')+part,children:new Map(),signals:[]})
      node=node.children.get(part)
    }
    node.signals.push({...signal,leaf:parts[parts.length-1]})
  }
  return root
}

// "[7:4]" or "[3]" -> {hi,lo}; null when malformed or outside the signal width.
export function parseSlice(text,width){
  const m=/^\[\s*(\d{1,5})\s*(?::\s*(\d{1,5})\s*)?\]$/.exec(String(text).trim())
  if(!m||!Number.isInteger(width)||width<1)return null
  const hi=Number(m[1]), lo=m[2]===undefined?hi:Number(m[2])
  return hi>=lo&&hi<width?{hi,lo}:null
}

// Returns the sliced bit string, or null when the value is unobserved or not
// representable (never guessed).
export function sliceValue(value,width,slice){
  if(value==null||!slice||slice.hi>=width)return null
  const bits=String(value).toLowerCase()
  if(!/^[01xz]+$/.test(bits)||bits.length>width)return null
  const padded=bits.padStart(width,/^[xz]/.test(bits)?bits[0]:'0')
  return padded.slice(width-1-slice.hi,width-slice.lo)
}

// Pixel x of a tick in [start,end], or null when outside the window.
export function tickToX(tick,start,end,width){
  if(end<start||width<1||tick<start||tick>end)return null
  if(end===start)return 0
  return Math.min(width-1,Number((tick-start)*BigInt(Math.floor(width))/(end-start)))
}

// Checkpoints without a registered tick are listed as unplaced, not drawn.
export function checkpointMarkers(checkpoints,start,end,width){
  const placed=[], unplaced=[]
  for(const c of checkpoints){
    const ok=typeof c.tick==='string'&&/^\d{1,19}$/.test(c.tick)
    const x=ok?tickToX(BigInt(c.tick),start,end,width):null
    if(x===null)unplaced.push({id:c.id,reason:ok?'range':'unknown'})
    else placed.push({id:c.id,tick:c.tick,x})
  }
  return {placed,unplaced}
}

// Expected waveform lanes stay separate from recorded lanes; no match verdict.
export function buildLanes(recorded,expected=[]){
  return [
    ...recorded.map(s=>({kind:'recorded',id:s.id,name:s.name})),
    ...expected.map(s=>({kind:'expected',id:s.id,name:s.name,verdict:'unknown'}))
  ]
}
