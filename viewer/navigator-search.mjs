// Compact catalog for the navigation worker. Keep hierarchy traversal iterative.
export function buildNavigatorCatalog(records){
  const kinds={spec:'Requirement',hierarchy:'Component',files:'Artifact',verification:'VerificationPattern'}
  const catalog=new Map(), byId=new Map(), positions=new Map()
  for(const [tab,kind] of Object.entries(kinds)){
    const rows=records.filter(r=>r.kind===kind).map(r=>({
      id:r.id,kind:r.kind,title:r.title||r.id,path:r.path,artifactKind:r.artifactKind,parent:r.parent
    })).sort((a,b)=>a.id.localeCompare(b.id))
    for(const row of rows)byId.set(row.id,row)
    const lookup=new Map(rows.map(r=>[r.id,r])), children=new Map(), roots=[]
    for(const row of rows){
      if(!row.parent||!lookup.has(row.parent)||row.parent===row.id)roots.push(row)
      else{
        if(!children.has(row.parent))children.set(row.parent,[])
        children.get(row.parent).push(row)
      }
    }
    const ordered=[], seen=new Set(), stack=roots.slice().reverse().map(row=>[row,0])
    const visit=()=>{
      while(stack.length){
        const [row,depth]=stack.pop()
        if(seen.has(row.id))continue
        seen.add(row.id)
        const kids=children.get(row.id)||[]
        ordered.push({...row,depth,hasChildren:!!kids.length,
          text:(row.id+' '+row.title+' '+(row.path||'')).toLocaleLowerCase()})
        for(let i=kids.length-1;i>=0;i--)stack.push([kids[i],depth+1])
      }
    }
    visit()
    // Malformed cycles remain discoverable without looping.
    for(const row of rows)if(!seen.has(row.id)){stack.push([row,0]);visit()}
    catalog.set(tab,ordered)
    positions.set(tab,new Map(ordered.map((row,index)=>[row.id,index])))
  }
  return {catalog,byId,positions}
}

export async function navigatorPage(data,{tab,term='',start=0,collapsed=[],bookmarks=[],reveal=null},
    current=()=>true,yieldControl=()=>new Promise(resolve=>setTimeout(resolve,0))){
  const rows=tab==='bookmarks'?bookmarks.map(id=>data.byId.get(id)).filter(Boolean):data.catalog.get(tab)||[]
  const query=term.toLocaleLowerCase(), closed=new Set(collapsed), hiddenDepth=[]
  const expanded=[]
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
