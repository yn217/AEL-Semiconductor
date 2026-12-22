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
