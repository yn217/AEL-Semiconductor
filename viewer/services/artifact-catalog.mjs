const kinds=new Set(['spec','rtl','sva','checker','coverage','test','uvm'])

// The source catalog belongs to a snapshot. Build it only when search needs
// it, and reuse both ordering and ID lookup across candidate selections.
export function createArtifactCatalog(getRecords){
  let owner=null, files=[], byId=new Map(), positions=new Map(), searchText=new Map()
  function refresh(){
    const records=getRecords()
    if(records===owner)return
    const next=[], index=new Map()
    for(const record of records){
      if(record.kind==='Artifact'&&record.hash){
        index.set(record.id,record)
        if(kinds.has(record.artifactKind))next.push(record)
      }
    }
    next.sort((a,b)=>(a.path||a.id).localeCompare(b.path||b.id))
    const kindsIndex=new Map()
    for(const [position,file] of next.entries()){
      if(!kindsIndex.has(file.artifactKind))kindsIndex.set(file.artifactKind,[])
      kindsIndex.get(file.artifactKind).push(position)
    }
    owner=records;files=next;byId=index;positions=kindsIndex;searchText=new Map()
  }
  return {
    list(){refresh();return files},
    get(id){refresh();return byId.get(id)},
    kindPositions(kind){refresh();return positions.get(kind)||[]},
    matches(file,needle){
      let value=searchText.get(file.id)
      if(value===undefined){
        value=[file.path||'',file.id].map(s=>s.toLocaleLowerCase())
        searchText.set(file.id,value)
      }
      return value.some(s=>s.includes(needle))
    }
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
  if(kind&&catalog.kindPositions){
    const positions=catalog.kindPositions(kind)
    let lo=0,hi=positions.length
    while(lo<hi){const mid=Math.floor((lo+hi)/2);if(positions[mid]<start)lo=mid+1;else hi=mid}
    for(let i=lo;i<positions.length&&positions[i]<end;i++){
      const position=positions[i], file=files[position]
      if(!needle||catalog.matches(file,needle))items.push(file)
      if(items.length===size){cursor=position+1;return {items,next:cursor<files.length?cursor:null}}
    }
    cursor=end
    return {items,next:cursor<files.length?cursor:null}
  }
  while(cursor<end&&items.length<size){
    const file=files[cursor++]
    if((!kind||file.artifactKind===kind)&&(!needle||
      (file.path||'').toLocaleLowerCase().includes(needle)||file.id.toLocaleLowerCase().includes(needle)))items.push(file)
  }
  return {items,next:cursor<files.length?cursor:null}
}
