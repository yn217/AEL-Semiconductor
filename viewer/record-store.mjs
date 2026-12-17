// Keep review lookups proportional to the selected artifact or requirement.
export class RecordStore extends Map {
  // Build privately in short slices so the browser can paint and respond
  // while a large catalog is being hydrated.
  static async create(records, {yieldControl=()=>new Promise(resolve=>setTimeout(resolve,0)),
    onProgress=()=>{}, budgetMs=8, now=()=>performance.now()}={}) {
    const store=new RecordStore()
    let started=now()
    for(let i=0;i<records.length;i++){
      const record=records[i]
      if(store.has(record.id))store.index(store.get(record.id),true)
      Map.prototype.set.call(store,record.id,record)
      store.index(record)
      if((i+1)%256===0 && now()-started>=budgetMs){
        onProgress(i+1,records.length)
        await yieldControl()
        started=now()
      }
    }
    return store
  }
  constructor(records=[]) {
    super()
    this.anchorCatalog=new Map()
    this.patternCatalog=new Map()
    this.destinationCatalog=new Map()
    this.searchIndexes=new Map()
    this.catalogVersion=0
    for(const record of records)this.set(record.id,record)
  }
  index(record, remove=false) {
    const keys=record.kind==='Anchor'?[[this.anchorCatalog,record.artifact]]:
      record.kind==='VerificationPattern'?
        [[this.destinationCatalog,'VerificationPattern'],
          ...(record.requirements||[]).map(id=>[this.patternCatalog,id])]:
        record.kind==='Artifact'?[[this.destinationCatalog,record.artifactKind]]:[]
    for(const [catalog,key] of keys){
      if(remove){
        const entries=catalog.get(key)
        entries?.delete(record.id)
        if(!entries?.size)catalog.delete(key)
      }else{
        if(!catalog.has(key))catalog.set(key,new Map())
        catalog.get(key).set(record.id,record)
      }
    }
  }
  set(id,record) {
    const previous=this.get(id)
    if(this.has(id))this.index(this.get(id),true)
    super.set(id,record)
    this.index(record)
    if(this.isDestination(previous)||this.isDestination(record))this.invalidateDestinations()
    return this
  }
  isDestination(record){return record?.kind==='Artifact'||record?.kind==='VerificationPattern'}
  invalidateDestinations(){this.catalogVersion++;this.searchIndexes.clear()}
  delete(id) {
    const previous=this.get(id)
    if(this.has(id))this.index(this.get(id),true)
    if(this.isDestination(previous))this.invalidateDestinations()
    return super.delete(id)
  }
  anchorsFor(id){return this.anchorCatalog.get(id)?.values()||[]}
  patternsFor(id){return this.patternCatalog.get(id)?.values()||[]}
  *destinationsFor(kinds){
    for(const kind of kinds)yield* this.destinationCatalog.get(kind)?.values()||[]
  }
  async searchDestinations(kinds, query, eligible, isCurrent=()=>true, limit=100) {
    query=query.trim().toLowerCase()
    if(!query) {
      const result=[]
      let count=0
      for(const record of this.destinationsFor(kinds)) {
        if(++count%2000===0) {
          await new Promise(resolve=>setTimeout(resolve,0))
          if(!isCurrent())return []
        }
        if(eligible(record))result.push(record)
        if(result.length>=limit)break
      }
      return result
    }
    const key=[...kinds].sort().join('|'), version=this.catalogVersion
    if(!this.searchIndexes.has(key)) {
      const build=async()=>{
        const runs=[]
        let entries=[]
        let count=0
        for(const record of this.destinationsFor(kinds)) {
          const title=(record.title||'').toLowerCase()
          const terms=new Set([record.id.toLowerCase(), title, ...title.split(/[^\p{L}\p{N}_-]+/u).filter(Boolean)])
          for(const term of terms)entries.push([term,record])
          if(++count%2000===0) {
            entries.sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0)
            runs.push(entries)
            entries=[]
            await new Promise(resolve=>setTimeout(resolve,0))
            if(version!==this.catalogVersion)return []
          }
        }
        entries.sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0)
        if(entries.length)runs.push(entries)
        return runs
      }
      if(this.searchIndexes.size>=4)this.searchIndexes.delete(this.searchIndexes.keys().next().value)
      this.searchIndexes.set(key,build())
    }
    const runs=await this.searchIndexes.get(key)
    if(!isCurrent() || version!==this.catalogVersion)return []
    const result=[], seen=new Set()
    let scanned=0
    for(const entries of runs) {
      let lo=0, hi=entries.length
      while(lo<hi) {
        const mid=(lo+hi)>>>1
        if(entries[mid][0]<query)lo=mid+1
        else hi=mid
      }
      for(let i=lo;i<entries.length && entries[i][0].startsWith(query);i++) {
        if(++scanned%2000===0) {
          await new Promise(resolve=>setTimeout(resolve,0))
          if(!isCurrent() || version!==this.catalogVersion)return []
        }
        const record=entries[i][1]
        if(!seen.has(record.id) && eligible(record)) {
          seen.add(record.id)
          result.push(record)
          if(result.length>=limit)return result
        }
      }
    }
    return result
  }
}
