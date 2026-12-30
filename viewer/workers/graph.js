/* Build immutable lookup tables off the UI thread. Keep link edges as IDs,
   avoiding a Cartesian expansion of shared verification patterns. */
self.onmessage=async()=>{
  try{
    // Fetch the catalog while the worker's own modules are loading.
    const [initial,matrix,spansModule,search,filesModule,navigator,palette]=await Promise.all([
      fetch('/api/snapshot'),import('../features/trace-graph/matrix-data.js'),import('../rendering/span-index.js'),
      import('../services/requirement-search.mjs'),import('../features/spec-rtl/file-search.mjs'),import('../services/navigator-search.mjs'),
      import('../state/palette-scope.mjs')
    ])
    const {matrixQuery}=matrix,{buildSpanIndexes}=spansModule,{createRequirementSearcher}=search
    const {fileCatalog,scopedFileCatalog,searchFiles}=filesModule,{buildNavigatorCatalog,navigatorPage}=navigator
    let response=initial
    let snapshot
    if(response.status===202){
      const initial=await response.json()
      self.postMessage({indexing:true,jobId:initial.jobId,session:initial.session})
      while(true){
        await new Promise(resolve=>setTimeout(resolve,350))
        const progress=await fetch(`/api/v1/index/jobs/${encodeURIComponent(initial.jobId)}`,{
          headers:{'X-SAEL-Session':initial.session||''}})
        if(!progress.ok)throw Error('index status unavailable')
        const job=(await progress.json()).data
        self.postMessage({indexing:true,jobId:initial.jobId,session:initial.session,state:job.state,progress:job.progress})
        if(job.state==='canceled')throw Error('index_canceled')
        if(job.state==='failed'){
          self.postMessage({error:'index_failed',message:job.message})
          return
        }
        if(job.state==='completed')break
      }
      response=await fetch('/api/snapshot')
    }
    if(!response.ok)throw Error(response.status)
    snapshot=await response.json()
    // Navigation is optional. Build its hierarchy when the navigator is first
    // opened so the comparison pane can become interactive sooner.
    // Windowed snapshots release records after hydration. Retain only the
    // compact navigation records needed by the lazy catalog builder.
    const navigationKinds=new Set(['Requirement','Component','Artifact','VerificationPattern'])
    const navigationRows=snapshot.records.filter(record=>navigationKinds.has(record.kind))
    let navigation=null
    let navigationTicket=-1
    const grouped=new Map()
    const outgoing=new Map(), incoming=new Map()
    const observedByCheckpoint=new Map()
    const approvedVerificationByCheckpoint=new Map()
    function add(map,key,value){
      if(!map.has(key))map.set(key,[])
      map.get(key).push(value)
    }
    function addOwner(key,owner){
      let owners=incoming.get(key)
      if(!owners){owners=new Set();incoming.set(key,owners)}
      owners.add(owner)
    }
    for(const r of snapshot.windowed?[]:snapshot.records){
      if(r.kind==='Trace'){
        add(grouped,r.from.id,r)
        if(r.reviewState==='rejected'||r.reviewState==='stale')continue
        if(r.relation==='observed_by'){
          let fields=observedByCheckpoint.get(r.from.id)
          if(!fields){fields=new Map();observedByCheckpoint.set(r.from.id,fields)}
          for(const anchor of r.anchors)add(fields,r.from.fieldId||'',anchor.anchorId)
        }else add(outgoing,r.from.id+'/'+r.relation,r)
        if(r.reviewState==='approved'&&['observed_by','realized_by'].includes(r.relation)){
          let approved=approvedVerificationByCheckpoint.get(r.from.id)
          if(!approved){approved=new Map();approvedVerificationByCheckpoint.set(r.from.id,approved)}
          for(const anchor of r.anchors)add(approved,r.from.fieldId||'',anchor.anchorId)
        }
        if(r.relation==='verified_by')addOwner(r.to.id,r.from.id)
        for(const a of r.anchors)addOwner(a.anchorId,r.from.id)
      }else if(r.kind==='Requirement'){
        for(const id of r.sourceAnchors||[])addOwner(id,r.id)
      }
    }
    // Index each anchor once, independent of file length and span width.
    const spans=snapshot.lazyAnchors?new Map():buildSpanIndexes(snapshot.records)
    const searchRows=snapshot.records.filter(r=>r.kind==='Requirement')
    const searchRequirements=createRequirementSearcher(searchRows,snapshot.windowed)
    let rtlCatalog=null
    function getRtlCatalog(){
      if(rtlCatalog)return rtlCatalog
      rtlCatalog=(async()=>{
        const records=new Map()
        for(let i=0;i<navigationRows.length;i++){
          const r=navigationRows[i]
          if(r.kind==='Artifact'&&r.artifactKind==='rtl'&&r.hash)
            records.set(r.id,{id:r.id,path:r.path,hash:r.hash,artifactKind:r.artifactKind})
          if(i&&i%8192===0)await new Promise(resolve=>setTimeout(resolve,0))
        }
        const rows=[...records.values()].sort((a,b)=>(a.path||a.id).localeCompare(b.path||b.id))
        return {records,files:fileCatalog(rows.map(r=>({...r,kind:'Artifact'})))}
      })().catch(error=>{rtlCatalog=null;throw error})
      return rtlCatalog
    }
    const fileTickets=new Map(), fileCaches=new Map(), fileScopes=new Map()
    let artifactCatalogs=null,paletteCatalog=null,catalogModule=null
    const catalogServices=()=>catalogModule??=import('../services/search-catalog.mjs')
    function getArtifactCatalogs(){
      return artifactCatalogs??=catalogServices().then(m=>m.buildArtifactCatalogs(navigationRows))
        .catch(error=>{artifactCatalogs=null;throw error})
    }
    function getPaletteCatalog(){
      return paletteCatalog??=Promise.all([catalogServices(),getArtifactCatalogs()])
        .then(([m,c])=>m.buildPaletteCatalog(navigationRows,c.files))
        .catch(error=>{paletteCatalog=null;throw error})
    }
    const paletteScopes=new Map()
    let paletteTicket=-1
    const paletteCaches=new Map()
    let query
    let matrixController
    let matrixSearchId
    function cancelMatrix(){
      if(matrixSearchId){
        fetch('/api/v1/matrix/cancel',{method:'POST',keepalive:true,
          headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
          body:JSON.stringify({snapshotId:snapshot.snapshotId,searchId:matrixSearchId})}).catch(()=>{})
        matrixSearchId=null
      }
      matrixController?.abort()
    }
    let latestSearchTicket=-1
    self.onmessage=async event=>{
      if(event.data?.type==='navigator-page'){
        const {ticket,...query}=event.data
        navigationTicket=ticket
        try{
          navigation??=buildNavigatorCatalog(navigationRows)
          const catalog=await navigation
          if(navigationTicket!==ticket)return
          const page=await navigatorPage(catalog,query,()=>navigationTicket===ticket)
          if(page&&navigationTicket===ticket)self.postMessage({type:'navigator-page',ticket,...page})
        }catch(error){
          navigation=null
          if(navigationTicket===ticket)self.postMessage({type:'navigator-page',ticket,error:String(error)})
        }
        return
      }
      if(event.data?.type==='palette-search'){
        const {ticket,term='',scope='all',offset=0}=event.data
        paletteTicket=ticket
        if(!palette.PALETTE_SCOPES.some(([id])=>id===scope&&id!=='commands'))return
        try{
          const paletteRows=await getPaletteCatalog()
          if(paletteTicket!==ticket)return
          if(!paletteScopes.has(scope))paletteScopes.set(scope,catalogServices().then(m=>m.scopePaletteCatalog(paletteRows,scope)))
          const rows=await paletteScopes.get(scope)
          if(paletteTicket!==ticket)return
          if(!paletteCaches.has(scope))paletteCaches.set(scope,{})
          const result=await searchFiles(rows,term,()=>paletteTicket===ticket,undefined,paletteCaches.get(scope),offset)
          if(result&&paletteTicket===ticket)self.postMessage({type:'palette-search',ticket,scope,offset,...result})
        }catch(error){
          paletteScopes.delete(scope)
          if(paletteTicket===ticket)self.postMessage({type:'palette-search',ticket,error:String(error)})
        }
        return
      }
      if(event.data?.type==='file-search-cancel'){
        fileTickets.delete(event.data.side)
        return
      }
      if(event.data?.type==='file-search'){
        const {side,ticket,term,kinds}=event.data
        if(!['left','right','diff','rtl-dialog'].includes(side))return
        fileTickets.set(side,ticket)
        const scope=JSON.stringify(kinds||[])
        if(!fileScopes.has(side)||fileScopes.get(side).key!==scope){
          fileScopes.set(side,{key:scope,catalog:null})
          fileCaches.set(side,{})
        }
        const rtl=side==='rtl-dialog'?await getRtlCatalog():null
        if(fileTickets.get(side)!==ticket)return
        const entry=fileScopes.get(side)
        let catalogs
        try{catalogs=rtl?null:await getArtifactCatalogs()}
        catch(error){if(fileTickets.get(side)===ticket)self.postMessage({type:'file-search',side,ticket,error:String(error)});return}
        if(fileTickets.get(side)!==ticket)return
        entry.catalog??=scopedFileCatalog(side==='diff'?catalogs.all:rtl?rtl.files:catalogs.files,kinds)
        const result=await searchFiles(entry.catalog,term,()=>fileTickets.get(side)===ticket,undefined,fileCaches.get(side),event.data.offset??0)
        if(result)self.postMessage({type:'file-search',side,ticket,offset:event.data.offset??0,...result,
          ...(rtl?{entries:result.ids.map(id=>rtl.records.get(id))}:{})})
        return
      }
      if(event.data?.type==='matrix-cancel'){
        cancelMatrix()
        return
      }
      if(event.data?.type==='search'){
        const {ticket,term=''}=event.data
        latestSearchTicket=ticket
        const items=await searchRequirements(term,()=>ticket===latestSearchTicket)
        if(items&&ticket===latestSearchTicket)self.postMessage({type:'search',ticket,items})
        return
      }
      if(snapshot.windowed){
        const {term='',flag='',flags='',match='all',order='source',start=0,size=100,ticket=0}=event.data
        cancelMatrix()
        matrixController=new AbortController()
        const current=matrixController
        const params=new URLSearchParams({term,flag,flags,match,order,start:String(start),size:String(size),ticket:String(ticket)})
        const searchId=term?crypto.randomUUID().replaceAll('-',''):null
        matrixSearchId=searchId
        if(searchId)params.set('searchId',searchId)
        try{
          let res
          for(let attempt=0;attempt<5;attempt++){
            res=await fetch('/api/browse/'+snapshot.snapshotId+'/matrix?'+params,{signal:current.signal})
            if(res.status!==429||attempt===4)break
            await new Promise((resolve,reject)=>{
              const abort=()=>{clearTimeout(timer);reject(new DOMException('Aborted','AbortError'))}
              const timer=setTimeout(()=>{current.signal.removeEventListener('abort',abort);resolve()},150*2**attempt)
              if(current.signal.aborted)abort()
              else current.signal.addEventListener('abort',abort,{once:true})
            })
          }
          if(res.status===429){self.postMessage({ticket,error:true,busy:true});return}
          if(!res.ok)throw Error('snapshot')
          self.postMessage(await res.json())
        }catch(error){if(error.name!=='AbortError')self.postMessage({ticket,error:true})}
        finally{if(matrixController===current)matrixSearchId=null}
        return
      }
      query??=Promise.resolve().then(()=>matrixQuery(snapshot.records,snapshot.profileId||'default'))
      try{self.postMessage((await query)(event.data))}
      catch{query=null;self.postMessage({ticket:event.data.ticket,error:true})}
    }
    self.postMessage({records:snapshot.records,page:snapshot.page,profileId:snapshot.profileId,
      projectId:snapshot.projectId,projectTitle:snapshot.projectTitle,profile:snapshot.profile,
      demo:snapshot.demo,snapshotId:snapshot.snapshotId,session:snapshot.session,instanceId:snapshot.instanceId,
      windowed:snapshot.windowed,lazyAnchors:snapshot.lazyAnchors,invalidAnchors:snapshot.invalidAnchors,
      decisionPreview:snapshot.decisionPreview,interactionPreview:snapshot.interactionPreview,
      grouped,outgoing,incoming,observedByCheckpoint,approvedVerificationByCheckpoint,spans})
    // Windowed snapshots use server-side matrix pages and only need the
    // requirement catalog for worker-side search after initial hydration.
    // Release build-only indexes once the structured clone has been queued;
    // the main thread owns its independent copy for rendering and navigation.
    if(snapshot.windowed){
      snapshot.records=[]
      grouped.clear()
      outgoing.clear()
      incoming.clear()
      observedByCheckpoint.clear()
      approvedVerificationByCheckpoint.clear()
      spans.clear()
    }
  }catch(error){self.postMessage({error:error?.message==='index_canceled'?'index_canceled':'worker'})}
}
