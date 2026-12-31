import {yieldToEventLoop} from '../services/cooperative-yield.mjs'
// Bound the auxiliary prefix index independently of the source catalog.
// Larger catalogs are searched cooperatively without retaining postings.
const MAX_SEARCH_POSTINGS = 250000
function destinationTerms(record) {
  const title=(record.title||'').toLowerCase()
  return new Set([record.id.toLowerCase(),title,...title.split(/[^\p{L}\p{N}_-]+/u).filter(Boolean)])
}
// Keep review lookups proportional to the selected artifact or requirement.
export class RecordStore extends Map {
  // Build privately in short slices so the browser can paint and respond
  // while a large catalog is being hydrated.
  static async create(records, {yieldControl=yieldToEventLoop,
    onProgress=()=>{}, onRecord=()=>{}, signal=null, budgetMs=8, now=()=>performance.now()}={}) {
    const store=new RecordStore()
    let started=now()
    for(let i=0;i<records.length;i++){
      if(i%256===0)signal?.throwIfAborted()
      const record=records[i]
      if(store.has(record.id))store.index(store.get(record.id),true)
      Map.prototype.set.call(store,record.id,record)
      store.index(record)
      onRecord(record)
      if((i+1)%256===0 && now()-started>=budgetMs){
        onProgress(i+1,records.length)
        await yieldControl()
        started=now()
      }
    }
    signal?.throwIfAborted()
    return store
  }
  constructor(records=[]) {
    super()
    this.anchorVersion=0
    this.anchorCatalog=new Map()
    this.sourceOwnerCatalog=new Map()
    this.patternCatalog=new Map()
    this.destinationCatalog=new Map()
    this.searchIndexes=new Map()
    this.destinationVersions=new Map()
    for(const record of records)this.set(record.id,record)
  }
  index(record, remove=false) {
    const keys=record.kind==='Anchor'?[[this.anchorCatalog,record.artifact]]:
      record.kind==='VerificationPattern'?
        [[this.destinationCatalog,'VerificationPattern'],
          ...(record.requirements||[]).map(id=>[this.patternCatalog,id])]:
      record.kind==='Requirement'?[[this.destinationCatalog,'Requirement'],
        ...[...new Set(record.sourceAnchors||[])].map(id=>[this.sourceOwnerCatalog,id])]:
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
    if(previous?.kind==='Anchor'||record.kind==='Anchor')this.anchorVersion++
    if(this.has(id))this.index(this.get(id),true)
    super.set(id,record)
    this.index(record)
    if(!previous||previous.kind!==record.kind||previous.artifactKind!==record.artifactKind||
      previous.title!==record.title)this.invalidateDestinations(previous,record)
    return this
  }
  destinationKind(record){
    return ['VerificationPattern','Requirement'].includes(record?.kind)?record.kind:
      record?.kind==='Artifact'?record.artifactKind:null
  }
  invalidateDestinations(...records){
    const kinds=new Set(records.map(record=>this.destinationKind(record)).filter(Boolean))
    if(!kinds.size)return
    for(const kind of kinds)this.destinationVersions.set(kind,(this.destinationVersions.get(kind)||0)+1)
    for(const key of this.searchIndexes.keys()){
      if(key.split('|').some(kind=>kinds.has(kind)))this.searchIndexes.delete(key)
    }
  }
  destinationVersion(kinds){return kinds.map(kind=>this.destinationVersions.get(kind)||0).join(',')}
  delete(id) {
    const previous=this.get(id)
    if(previous?.kind==='Anchor')this.anchorVersion++
    if(this.has(id))this.index(this.get(id),true)
    this.invalidateDestinations(previous)
    return super.delete(id)
  }
  clear() {
    this.anchorVersion++
    // Map.clear alone would leave the secondary catalogs and in-flight
    // destination searches pointing at records from the previous snapshot.
    const kinds=new Set([...this.destinationCatalog.keys(),...this.destinationVersions.keys()])
    for(const kind of kinds)this.destinationVersions.set(kind,(this.destinationVersions.get(kind)||0)+1)
    this.searchIndexes.clear()
    this.anchorCatalog.clear()
    this.sourceOwnerCatalog.clear()
    this.patternCatalog.clear()
    this.destinationCatalog.clear()
    super.clear()
  }
  anchorsFor(id){return this.anchorCatalog.get(id)?.values()||[]}
  sourceOwnersFor(id){return this.sourceOwnerCatalog.get(id)?.values()||[]}
  patternsFor(id){return this.patternCatalog.get(id)?.values()||[]}
  *destinationsFor(kinds){
    for(const kind of kinds)yield* this.destinationCatalog.get(kind)?.values()||[]
  }
  async searchDestinations(kinds, query, eligible, isCurrent=()=>true, limit=100) {
    if(!Number.isSafeInteger(limit)||limit<1||!isCurrent())return []
    kinds=[...new Set(kinds)].sort()
    query=query.trim().toLowerCase()
    if(!query) {
      const result=[]
      let count=0
      for(const record of this.destinationsFor(kinds)) {
        if(++count%2000===0) {
          await yieldToEventLoop()
          if(!isCurrent())return []
        }
        if(eligible(record))result.push(record)
        if(result.length>=limit)break
      }
      return result
    }
    const key=kinds.join('|'), version=this.destinationVersion(kinds)
    if(!this.searchIndexes.has(key)) {
      const build=async()=>{
        const runs=[]
        let entries=[]
        let count=0,postings=0,sliceStarted=performance.now()
        for(const record of this.destinationsFor(kinds)) {
          const terms=destinationTerms(record)
          if(postings+terms.size>MAX_SEARCH_POSTINGS)return null
          postings+=terms.size
          for(const term of terms)entries.push([term,record])
          if(++count%2000===0||entries.length>=10000||performance.now()-sliceStarted>=8) {
            entries.sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0)
            runs.push(entries)
            entries=[]
            await yieldToEventLoop()
            if(version!==this.destinationVersion(kinds))return []
            sliceStarted=performance.now()
          }
        }
        entries.sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0)
        if(entries.length)runs.push(entries)
        return runs
      }
      if(this.searchIndexes.size>=4)this.searchIndexes.delete(this.searchIndexes.keys().next().value)
      const pending=build().catch(error=>{
        if(this.searchIndexes.get(key)===pending)this.searchIndexes.delete(key)
        throw error
      })
      this.searchIndexes.set(key,pending)
    }else{
      // Keep frequently used catalogs resident when other kinds are searched.
      const cached=this.searchIndexes.get(key)
      this.searchIndexes.delete(key)
      this.searchIndexes.set(key,cached)
    }
    const runs=await this.searchIndexes.get(key)
    if(!isCurrent() || version!==this.destinationVersion(kinds))return []
    if(runs===null){
      // Keep the overflow marker cached. Scan only until enough matches are
      // found, yielding regularly so selection and cancellation stay usable.
      const result=[]
      let scanned=0,sliceStarted=performance.now()
      for(const record of this.destinationsFor(kinds)){
        if(++scanned%2000===0||performance.now()-sliceStarted>=8){
          await yieldToEventLoop()
          if(!isCurrent()||version!==this.destinationVersion(kinds))return []
          sliceStarted=performance.now()
        }
        if(eligible(record)&&[...destinationTerms(record)].some(term=>term.startsWith(query)))result.push(record)
        if(result.length>=limit)break
      }
      return result
    }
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
          await yieldToEventLoop()
          if(!isCurrent() || version!==this.destinationVersion(kinds))return []
        }
        const record=this.get(entries[i][1].id)
        if(!record)continue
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
