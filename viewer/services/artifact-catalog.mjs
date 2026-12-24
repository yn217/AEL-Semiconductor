const kinds=new Set(['spec','rtl','sva','checker','coverage','test','uvm'])

// The source catalog belongs to a snapshot. Build it only when search needs
// it, and reuse both ordering and ID lookup across candidate selections.
export function createArtifactCatalog(getRecords){
  let owner=null, files=[], byId=new Map()
  function refresh(){
    const records=getRecords()
    if(records===owner)return
    const next=[]
    for(const record of records){
      if(record.kind==='Artifact'&&record.hash&&kinds.has(record.artifactKind))next.push(record)
    }
    next.sort((a,b)=>(a.path||a.id).localeCompare(b.path||b.id))
    const index=new Map()
    for(const file of next)index.set(file.id,file)
    owner=records;files=next;byId=index
  }
  return {
    list(){refresh();return files},
    get(id){refresh();return byId.get(id)}
  }
}

// Bound work per interaction even when a query matches no files. The cursor
// is a position in the snapshot's sorted catalog, including non-matches.
export function searchArtifactPage(catalog,{kind,query='',start=0,size=40,scanLimit=1000}={}){
  if(!Number.isSafeInteger(start)||start<0||!Number.isSafeInteger(size)||size<1||
    !Number.isSafeInteger(scanLimit)||scanLimit<1)throw Error('Invalid catalog page')
  const files=catalog.list(), needle=query.trim().toLocaleLowerCase(), items=[]
  if(start>files.length)throw Error('Invalid catalog cursor')
  let cursor=start, end=Math.min(files.length,start+scanLimit)
  while(cursor<end&&items.length<size){
    const file=files[cursor++]
    if((!kind||file.artifactKind===kind)&&(!needle||
      (file.path||'').toLocaleLowerCase().includes(needle)||file.id.toLocaleLowerCase().includes(needle)))items.push(file)
  }
  return {items,next:cursor<files.length?cursor:null}
}
