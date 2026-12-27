import {yieldToEventLoop} from '../../services/cooperative-yield.mjs'
const kinds=new Set(['spec','rtl','test','uvm','sva','checker','coverage'])
// At most 8 MiB per active search cache for dense result membership.
const maxBitsetRows=64*1024*1024
function* matchingBitIndexes(bits){
  for(let word=0;word<bits.length;word++){
    // Yield a scheduling marker even for long runs of empty words.
    if(word&&word%4096===0)yield -1
    let value=bits[word]>>>0
    while(value){
      const bit=31-Math.clz32(value&-value)
      yield word*32+bit
      value=(value&(value-1))>>>0
    }
  }
}
// Normalize only the search key. Artifact IDs and paths retain their source spelling.
export const searchKey=value=>value.normalize('NFKC').toLowerCase()

export function isComparableArtifact(record){
  return record.kind==='Artifact'&&(kinds.has(record.artifactKind)||
    record.artifactKind==='log'&&/\.(log|txt|json|jsonl|csv|out)$/i.test(record.path||''))
}

export function fileCatalog(records,allArtifacts=false){
  return records.filter(r=>allArtifacts?r.kind==='Artifact'&&!!r.hash&&!!r.path:isComparableArtifact(r))
    .map(r=>({id:r.id,kind:r.artifactKind,text:searchKey(r.path+' '+r.id)}))
}

// Restrict the worker catalog before searching so counts and pages describe
// only the requested artifact types.
export function scopedFileCatalog(catalog,kinds){
  if(!Array.isArray(kinds)||!kinds.length)return catalog
  const allowed=new Set(kinds)
  return catalog.filter(file=>allowed.has(file.kind))
}

// Run in the graph worker. Yield periodically so newer searches can cancel
// a long substring scan. Only IDs and the total cross back to the UI.
export async function searchFiles(catalog,term,isCurrent=()=>true,
    yieldControl=yieldToEventLoop,cache=null,offset=0){
  if(!Number.isSafeInteger(offset)||offset<0)throw Error('Invalid file page')
  // Even the immediate empty-query path must not invalidate a newer search.
  if(!isCurrent())return null
  const query=searchKey(term), ids=[]
  if(!query){
    if(cache){cache.query='';cache.positions=null;cache.bits=null;cache.checkpoints=null}
    return {ids:catalog.slice(offset,offset+100).map(r=>r.id),total:catalog.length}
  }
  if(cache?.query===query){
    if(!isCurrent())return null
    if(offset>=cache.total)return {ids:[],total:cache.total}
    if(cache.positions){
      return {ids:Array.from(cache.positions.subarray(offset,offset+100),i=>catalog[i].id),total:cache.total}
    }
    if(cache.checkpoints){
      let matched=0,index=0
      for(const [count,position] of cache.checkpoints){
        if(count<=offset&&count>=matched){matched=count;index=position}
      }
      for(let work=0;index<catalog.length&&matched<offset+100;index++,work++){
        if(work&&work%4096===0){await yieldControl();if(!isCurrent())return null}
        if(catalog[index].text.includes(query)){
          if(matched>=offset)ids.push(catalog[index].id)
          matched++
        }
      }
      return isCurrent()?{ids,total:cache.total}:null
    }
  }
  const previous=cache?.positions&&query.startsWith(cache.query)?cache.positions:null
  const previousBits=cache?.bits&&query.startsWith(cache.query)?cache.bits:null
  let bits=null
  const positions=cache?[]:null
  const checkpoints=cache?new Map([[0,0]]):null
  // Spread the fixed checkpoint budget over the entire catalog, including
  // catalogs larger than 256 * 10000 matches. A match count cannot exceed
  // the catalog length, so this also bounds the number of checkpoints.
  const checkpointStride=Math.max(10000,Math.ceil(catalog.length/255))
  let total=0
  const candidates=previousBits?matchingBitIndexes(previousBits):previous||catalog.keys()
  let examined=0
  for(const index of candidates){
    if(index<0||examined&&examined%4096===0){
      await yieldControl()
      if(!isCurrent())return null
    }
    if(index<0)continue
    examined++
    if(catalog[index].text.includes(query)){
      // Sparse checkpoints keep paging bounded even when the match list
      // exceeds the in-memory position limit.
      if(checkpoints&&total%checkpointStride===0&&checkpoints.size<256)checkpoints.set(total,index)
      if(total>=offset&&ids.length<100)ids.push(catalog[index].id)
      total++
      if(positions&&total<=200000)positions.push(index)
      if(cache&&total===200001&&catalog.length<=maxBitsetRows){
        bits=new Uint32Array(Math.ceil(catalog.length/32))
        for(let i=0;i<positions.length;i++){
          const prior=positions[i]
          bits[prior>>>5]|=1<<(prior&31)
          if(i%4096===4095){await yieldControl();if(!isCurrent())return null}
        }
      }
      if(bits)bits[index>>>5]|=1<<(index&31)
    }
  }
  if(cache&&isCurrent()){
    cache.query=query
    cache.positions=total<=200000?Uint32Array.from(positions):null
    cache.bits=cache.positions?null:bits
    cache.total=total
    cache.checkpoints=cache.positions?null:checkpoints
  }
  return isCurrent()?{ids,total}:null
}
