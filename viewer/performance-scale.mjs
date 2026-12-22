// v0.40 rendering optimization candidate contract (docs/rendering-advanced-optimization-contract.md).
// Candidate, unmeasured: nothing here claims a performance result.
export const INSTANCE_BYTES=24
export const FORMAT_VERSION=1
const MAGIC=0x42454153, ENDIAN_MARK=0x0102, HEADER_BYTES=28, MAX_INSTANCES=4_000_000

const fnv1a=bytes=>{let h=0x811c9dc5;for(const b of bytes){h^=b;h=Math.imul(h,0x01000193)>>>0}return h>>>0}
const isU=(v,max)=>Number.isInteger(v)&&v>=0&&v<=max

export function packInstances(items){
  if(items.length>MAX_INSTANCES)throw new RangeError('too many instances')
  const buffer=new ArrayBuffer(items.length*INSTANCE_BYTES), dv=new DataView(buffer)
  items.forEach((it,i)=>{
    if(!isU(it.symbol,0xffff)||!isU(it.style,0xffff)||!isU(it.entity,0xffffffff))
      throw new RangeError(`instance ${i}: symbol/style/entity out of range`)
    for(const k of ['x','y','w','h'])if(!Number.isFinite(it[k]))throw new RangeError(`instance ${i}: ${k} not finite`)
    const o=i*INSTANCE_BYTES
    dv.setFloat32(o,it.x,true);dv.setFloat32(o+4,it.y,true)
    dv.setFloat32(o+8,it.w,true);dv.setFloat32(o+12,it.h,true)
    dv.setUint16(o+16,it.symbol,true);dv.setUint16(o+18,it.style,true);dv.setUint32(o+20,it.entity,true)
  })
  return buffer
}

export function unpackInstance(buffer,index,byteOffset=0){
  const dv=new DataView(buffer),o=byteOffset+index*INSTANCE_BYTES
  return {x:dv.getFloat32(o,true),y:dv.getFloat32(o+4,true),w:dv.getFloat32(o+8,true),h:dv.getFloat32(o+12,true),
    symbol:dv.getUint16(o+16,true),style:dv.getUint16(o+18,true),entity:dv.getUint32(o+20,true)}
}

// Layout: header | meta JSON (padded to 4) | instances. Digest is a 32-bit
// corruption check, not a cryptographic digest.
export function encodeScene({snapshot,profile,items}){
  const meta=new TextEncoder().encode(JSON.stringify({snapshot,profile}))
  const metaPad=(4-meta.length%4)%4, offset=HEADER_BYTES+meta.length+metaPad
  const data=new Uint8Array(packInstances(items))
  const out=new Uint8Array(offset+data.length), dv=new DataView(out.buffer)
  out.set(meta,HEADER_BYTES);out.set(data,offset)
  dv.setUint32(0,MAGIC,true);dv.setUint16(4,FORMAT_VERSION,true);dv.setUint16(6,ENDIAN_MARK,true)
  dv.setUint32(8,out.length,true);dv.setUint32(12,items.length,true);dv.setUint32(16,INSTANCE_BYTES,true)
  dv.setUint32(20,offset,true);dv.setUint32(24,fnv1a(out.subarray(HEADER_BYTES)),true)
  return out.buffer
}

export function decodeScene(buffer,{snapshot,profile}){
  const fail=reason=>({ok:false,reason})
  if(!(buffer instanceof ArrayBuffer)||buffer.byteLength<HEADER_BYTES)return fail('truncated')
  const dv=new DataView(buffer)
  if(dv.getUint32(0,true)!==MAGIC)return fail('bad-magic')
  if(dv.getUint16(4,true)!==FORMAT_VERSION)return fail('unknown-version')
  if(dv.getUint16(6,true)!==ENDIAN_MARK)return fail('endian-mismatch')
  const length=dv.getUint32(8,true),count=dv.getUint32(12,true),stride=dv.getUint32(16,true),offset=dv.getUint32(20,true)
  if(length!==buffer.byteLength)return fail('length-mismatch')
  if(stride!==INSTANCE_BYTES||count>MAX_INSTANCES)return fail('bad-stride-or-count')
  if(offset<HEADER_BYTES||offset%4||offset+count*stride!==length)return fail('bad-section')
  if(fnv1a(new Uint8Array(buffer,HEADER_BYTES))!==dv.getUint32(24,true))return fail('digest-mismatch')
  let meta
  try{meta=JSON.parse(new TextDecoder().decode(new Uint8Array(buffer,HEADER_BYTES,offset-HEADER_BYTES)).replace(/\0+$/,''))}
  catch{return fail('bad-meta')}
  if(meta.snapshot!==snapshot||meta.profile!==profile)return fail('snapshot-or-profile-mismatch')
  return {ok:true,count,offset,meta}
}

// Waveform pyramid. Sample: {v:number} known, {u:true} unknown (X/Z), null = no data.
const EMPTY={n:0,first:null,last:null,transitions:0,hasUnknown:false,min:null,max:null}
export function summarizeBucket(samples){
  let s={...EMPTY}
  for(const x of samples)s=mergeBuckets(s,leaf(x))
  return s
}
function leaf(x){
  if(x==null)return {...EMPTY}
  const known=!x.u
  return {n:1,first:x,last:x,transitions:0,hasUnknown:!known,min:known?x.v:null,max:known?x.v:null}
}
const same=(a,b)=>!!a.u===!!b.u&&(a.u||a.v===b.v)
const lo=(a,b)=>a===null?b:b===null?a:Math.min(a,b)
const hi=(a,b)=>a===null?b:b===null?a:Math.max(a,b)
// Transition between adjacent buckets is counted exactly once, in the merge.
export function mergeBuckets(a,b){
  if(!a.n)return {...b};if(!b.n)return {...a}
  return {n:a.n+b.n,first:a.first,last:b.last,transitions:a.transitions+b.transitions+(same(a.last,b.first)?0:1),
    hasUnknown:a.hasUnknown||b.hasUnknown,min:lo(a.min,b.min),max:hi(a.max,b.max)}
}
export function buildPyramid(samples,fanout=4){
  if(!Number.isInteger(fanout)||fanout<2)throw new RangeError('fanout must be >=2')
  let level=samples.map(leaf);const levels=[level]
  while(level.length>1){
    const next=[]
    for(let i=0;i<level.length;i+=fanout)next.push(level.slice(i,i+fanout).reduce(mergeBuckets))
    levels.push(level=next)
  }
  return levels
}

// Targets are candidates (p95, ms). Anything not measured 30 times with
// verified correctness stays "unknown"; no value is assumed.
export const TARGETS_MS={workbench:800,cachedDiagram:200,hierarchy:50,waveform100x500:200,hoverOverlay:16.7}
export function evaluateTarget(name,trials,{required=30}={}){
  const goal=TARGETS_MS[name]
  if(goal===undefined)return {verdict:'unknown',reason:'undefined-target'}
  const ok=(trials??[]).filter(t=>t.state==='success'&&t.correct===true&&Number.isFinite(t.ms))
  if(ok.length<required||ok.length!==(trials??[]).length)return {verdict:'unknown',reason:'incomplete-or-unverified',samples:ok.length}
  const sorted=ok.map(t=>t.ms).sort((x,y)=>x-y), p95=sorted[Math.ceil(sorted.length*.95)-1]
  return {verdict:p95<=goal?'pass':'fail',p95Ms:p95,goalMs:goal,samples:ok.length}
}

// Prefetch: foreground wins, generation change cancels, byte budget bounds queue.
export function createPrefetchQueue({byteBudget}){
  let generation=0,used=0,queue=[]
  return {
    enqueue(job){
      if(job.generation!==generation||used+job.bytes>byteBudget)return false
      used+=job.bytes;queue.push(job);return true
    },
    bumpGeneration(){generation++;queue=[];used=0;return generation},
    next({foregroundBusy}){return foregroundBusy?null:queue.shift()??null},
    get generation(){return generation},get queued(){return queue.length}
  }
}
