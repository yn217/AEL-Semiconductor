import {yieldToEventLoop} from './cooperative-yield.mjs'
// Catalogs are immutable snapshots. Keep a small set of complete query
// results so paging does not rescan every source or requirement.
const queryIndexes=new WeakMap()
function queryCache(data){
  let cache=queryIndexes.get(data)
  if(!cache){cache=new Map();queryIndexes.set(data,cache)}
  return cache
}
// Compact catalog for the navigation worker. Keep hierarchy traversal iterative.
export async function buildNavigatorCatalog(records,{
  yieldControl=yieldToEventLoop,current=()=>true
}={}){
  const kinds={spec:'Requirement',hierarchy:'Component',files:'Artifact',verification:'VerificationPattern'}
  const catalog=new Map(), byId=new Map(), positions=new Map()
  const buckets=new Map(Object.values(kinds).map(kind=>[kind,[]]))
  let work=0
  const pause=()=>++work%2048===0
  async function checkpoint(){await yieldControl();return current()}
  for(const item of records){
    if(pause()&&!await checkpoint())return null
    buckets.get(item.kind)?.push({id:item.id,kind:item.kind,title:item.title||item.id,
      path:item.path,artifactKind:item.artifactKind,parent:item.parent})
  }
  // Sort bounded runs and merge cooperatively so a large catalog cannot
  // monopolize the worker that also serves comparison and search requests.
  async function sorted(rows){
    const compare=(a,b)=>a.id.localeCompare(b.id)
    let runs=[]
    for(let i=0;i<rows.length;i+=2048){
      runs.push(rows.slice(i,i+2048).sort(compare))
      if(!await checkpoint())return null
    }
    while(runs.length>1){
      const merged=[]
      for(let i=0;i<runs.length;i+=2){
        if(!runs[i+1]){merged.push(runs[i]);continue}
        const a=runs[i],b=runs[i+1],out=[]
        let x=0,y=0
        while(x<a.length||y<b.length){
          if(pause()&&!await checkpoint())return null
          out.push(y===b.length||x<a.length&&compare(a[x],b[y])<=0?a[x++]:b[y++])
        }
        merged.push(out)
      }
      runs=merged
    }
    return runs[0]||[]
  }
  for(const [tab,kind] of Object.entries(kinds)){
    const rows=await sorted(buckets.get(kind))
    if(!rows)return null
    const lookup=new Map(), children=new Map(), roots=[]
    for(const row of rows){
      if(pause()&&!await checkpoint())return null
      byId.set(row.id,row);lookup.set(row.id,row)
    }
    for(const row of rows){
      if(pause()&&!await checkpoint())return null
      if(!row.parent||!lookup.has(row.parent)||row.parent===row.id)roots.push(row)
      else{
        if(!children.has(row.parent))children.set(row.parent,[])
        children.get(row.parent).push(row)
      }
    }
    const ordered=[], seen=new Set(), stack=[], position=new Map()
    for(let i=roots.length-1;i>=0;i--){
      if(pause()&&!await checkpoint())return null
      stack.push([roots[i],0])
    }
    const visit=async()=>{
      while(stack.length){
        if(pause()&&!await checkpoint())return false
        const [row,depth]=stack.pop()
        if(seen.has(row.id))continue
        seen.add(row.id)
        const kids=children.get(row.id)||[]
        position.set(row.id,ordered.length)
        ordered.push({...row,depth,hasChildren:!!kids.length,
          text:(row.id+' '+row.title+' '+(row.path||'')).toLocaleLowerCase()})
        for(let i=kids.length-1;i>=0;i--){
          if(pause()&&!await checkpoint())return false
          stack.push([kids[i],depth+1])
        }
      }
      return true
    }
    if(!await visit())return null
    // Malformed cycles remain discoverable without looping.
    for(const row of rows){
      if(pause()&&!await checkpoint())return null
      if(!seen.has(row.id)){stack.push([row,0]);if(!await visit())return null}
    }
    catalog.set(tab,ordered)
    positions.set(tab,position)
  }
  return current()?{catalog,byId,positions}:null
}

export async function navigatorPage(data,{tab,term='',start=0,collapsed=[],bookmarks=[],reveal=null},
    current=()=>true,yieldControl=yieldToEventLoop){
  const rows=tab==='bookmarks'?bookmarks.map(id=>data.byId.get(id)).filter(Boolean):data.catalog.get(tab)||[]
  const query=term.toLocaleLowerCase(), closed=new Set(collapsed), hiddenDepth=[]
  const expanded=[]
  if(query&&tab!=='bookmarks'){
    const cache=queryCache(data), key=JSON.stringify([tab,query])
    let positions=cache.get(key)
    if(positions){cache.delete(key);cache.set(key,positions)}
    else{
      // A complete cached prefix is a safe candidate set for a longer query.
      let candidates=null, prefixLength=0
      for(const [cachedKey,cachedPositions] of cache){
        const [cachedTab,cachedQuery]=JSON.parse(cachedKey)
        if(cachedTab===tab&&cachedQuery.length>prefixLength&&query.startsWith(cachedQuery)){
          candidates=cachedPositions;prefixLength=cachedQuery.length
        }
      }
      let matches=[]
      const items=[];let total=0
      for(let i=0;i<(candidates?candidates.length:rows.length);i++){
        if(i&&i%4096===0){await yieldControl();if(!current())return null}
        const position=candidates?candidates[i]:i, row=rows[position]
        if(!(row.text||(row.id+' '+row.title+' '+(row.path||'')).toLocaleLowerCase()).includes(query))continue
        if(total>=start&&items.length<60)items.push(row)
        total++
        if(matches){
          if(total>1000000)matches=null
          else matches.push(position)
        }
      }
      if(!current())return null
      if(matches){
        cache.set(key,Uint32Array.from(matches))
        while(cache.size>4)cache.delete(cache.keys().next().value)
      }
      return {items,total,start,expanded}
    }
    const first=Math.max(0,Math.ceil(start))
    const items=Array.from(positions.subarray(first,first+60),i=>rows[i])
    return current()?{items,total:positions.length,start,expanded}:null
  }
  if(reveal&&!query&&tab!=='bookmarks'){
    const target=data.byId.get(reveal), visited=new Set()
    let parent=target?.parent
    while(target&&parent&&data.byId.get(parent)?.kind===target.kind&&!visited.has(parent)){
      visited.add(parent)
      if(closed.delete(parent))expanded.push(parent)
      parent=data.byId.get(parent)?.parent
    }
  }
  // The common unfiltered view can page directly without scanning the catalog.
  if(!query&&!closed.size&&tab!=='bookmarks'){
    const position=data.positions.get(tab)?.get(reveal)
    if(position!==undefined)start=Math.floor(position/60)*60
    start=Math.min(Math.max(0,start),Math.max(0,Math.floor((rows.length-1)/60)*60))
    return current()?{items:rows.slice(start,start+60),total:rows.length,start,expanded}:null
  }
  const items=[];let total=0, pageBuffer=[]
  for(let i=0;i<rows.length;i++){
    if(i&&i%4096===0){await yieldControl();if(!current())return null}
    const row=rows[i]
    if(!query&&tab!=='bookmarks'){
      while(hiddenDepth.length&&row.depth<=hiddenDepth.at(-1))hiddenDepth.pop()
      if(hiddenDepth.length)continue
      if(closed.has(row.id))hiddenDepth.push(row.depth)
    }
    if(query&&!(row.text||(row.id+' '+row.title+' '+(row.path||'')).toLocaleLowerCase()).includes(query))continue
    if(reveal&&!query){
      if(total%60===0)pageBuffer=[]
      pageBuffer.push(row)
      if(row.id===reveal){start=Math.floor(total/60)*60;items.splice(0,items.length,...pageBuffer)}
      else if(total>=start&&items.length<60)items.push(row)
    }else if(total>=start&&items.length<60)items.push(row)
    total++
  }
  return current()?{items,total,start,expanded}:null
}
