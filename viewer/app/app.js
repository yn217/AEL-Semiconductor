import {createWorkspaceManifest,readWorkspaceManifest} from '../state/workspace-session.mjs'
import {applyGrid,setStatus,installDialogFocusRestoration} from '../components/accessibility.mjs'
import {clearManualSessionDrafts} from '../features/gap-review/session-draft.mjs'
import {clearReviewSessionDrafts} from '../features/spec-rtl/review-session-drafts.mjs'
import {showOriginalPdf} from '../components/original-pdf.mjs'
import {showOriginalDocx} from '../components/original-docx.mjs'
import {recentWorkspaceHistory,readWorkspaceMetadata,restoreWorkspaceState,switchWorkspaceTabToCurrent,workspaceStorageKey,createLayoutSaver,splitPaneWidths,sourceTabViewState,sourceTabPosition,workspacePinnedId,workspacePaneFocus} from '../state/workspace-layout.mjs'
import {bindLazyButton,createLazyFeature} from '../services/lazy-action.mjs'
import {setupSourceDensity} from '../components/source-density.mjs'
import {createAnchorResolver} from '../features/spec-rtl/anchor-resolver.mjs'
import {createRelatedStepQueue} from '../state/related-step-queue.mjs'
import {setupSpecFiles} from '../features/spec-rtl/spec-files.mjs'
import {setupWorkGuide,setupWorkModes,workModeFor,guideAction,resumePanes} from '../components/work-guide.mjs'
import {createSelectionContext,createSelectionChangePublisher,describeSelection,temporalVisitIdentity} from '../state/selection-context.mjs'
import {readWorkspaceDeepLink} from '../state/workspace-deep-link.mjs'
import {createNavigationIntents,workspaceHistoryDirection} from '../state/navigation-intents.mjs'
import {request as fetch} from '../services/connection.mjs'
import {waitForShared,createSharedReads} from '../services/wait-for-shared.mjs'
import {createSourcePreviewLoader,visibleSourcePosition} from '../features/spec-rtl/source-window.mjs'
import {createSourceActionSelection} from '../features/spec-rtl/source-window.mjs'
import {cancelCenterOnUserInput} from '../features/spec-rtl/source-window.mjs'
import {setupSourceLocations} from '../features/spec-rtl/source-location.mjs'
import {sourcePaintSpans,sourceWindowSpans,singlePaintRange,hasVisibleSourcePaint} from '../rendering/source-paint.mjs'
import {samePackedHighlightWindow} from '../features/spec-rtl/source-window.mjs'
import {pointerSourceRange,sourceSelectionPoint,selectionPaneToPreserve} from '../features/spec-rtl/pointer-source-range.mjs'
import {stimulusForCheckpoint,stimulusTiming} from '../state/checkpoint-context.mjs'
import {setWritable,statusMode,changeNoticeKey,validChangeNotice} from '../services/connection.mjs'
import {fieldPage,tracesForField,itemPosition,checkpointEntries,observedSummaries,verificationSummaries,
  projectedFieldPage,traceAnchorPage,listMembership,hasCheckerObservation,observationKinds} from '../services/field-pages.mjs'
import {anchorsAt,anchorsPageAt,anchorsInSelection,selectionAnchorPage,buildSpanIndexes,buildHighlightIndex,visibleHighlights,columnHighlights,hasAnchorAt,highlightLinesInWindow,createArtifactGroups,nextHighlightColumn,paintAnchorsInWindow} from '../rendering/span-index.js'
import {createDeferredTopology} from '../features/spec-rtl/deferred-topology.mjs'
import {setupHierarchy,ancestors} from '../components/hierarchy.js'
import {markdownLine,markdownFenceRows,markdownTableRows,diagramReference,projectReference,createMarkdownRenderCache,markdownRenderKey} from '../rendering/markdown-line.js'
import {mathExpressions,extractMathBlock,openMathPreview} from '../rendering/math-preview.mjs'
import {setupDiagramPreviews} from '../features/spec-rtl/diagram-preview.mjs'
import {createLazySourceSearch} from '../components/lazy-source-search.mjs'
import {rightSearchPane} from '../features/spec-rtl/source-search-target.mjs'
import {createArtifactCatalog} from '../services/artifact-catalog.mjs'
import {rtlAvailability,rtlLinkSummary} from '../features/spec-rtl/link-availability.mjs'
import {setupTraceDock} from '../features/trace-graph/trace-dock.mjs'
import {setupReverseTarget,setupForwardTarget,setupReverseSelectionDetails} from '../features/trace-graph/reverse-target.mjs'
import {RecordStore} from '../state/record-store.mjs'
import {firstRowAfter,reusableWindowRow,mappedFocusIndex,mappedRows,mappedRowIndex,invalidateMappedRows,syncMappedTabStop,sourcePageForViewport,sourceWindowStep,sourceWindowFirst,sourceWindowKey,sourceMapCoverage,createSourceRowLoader,createSourcePageCache,createPrefetchSlots,createPaneCenterQueue,createSelectionLookup,sourceColumnLength,sourceColumns,focusHorizontalDelta,contextScrollDelta,linkedColumnPage,spanTouchesLine,latestSourceScroll} from '../features/spec-rtl/source-window.mjs'
import {unpackDisplaySpans,readDisplaySpans,createDisplaySpanCache,createDisplayWindowCache,displayWindowKey} from '../rendering/span-wire.mjs'
import {setupArtifactTabs} from '../components/artifact-tabs.js'
import {syncMarkdownCellTabStops} from '../components/markdown-cell-navigation.mjs'
import {paneFocusShortcut,focusSourcePane} from '../features/spec-rtl/source-window.mjs'
import {createCommandRegistry} from '../state/command-registry.mjs'
import {bindResultListNavigation} from '../components/result-list-navigation.mjs'
import {PALETTE_SCOPES,paletteCommands,paletteTarget,samePaletteTarget,createPaletteHistory,paletteResultContext} from '../state/palette-scope.mjs'
import {setupLinkOverlay} from '../rendering/link-overlay.js'
import {setupAnchorScrollSync,createScrollAnchorResolver} from '../rendering/anchor-scroll-sync.mjs'
import {traceEndpointGroups,candidateRanges,visibleLineWindow,visibleSpanElements,sourceRangePoint,sourceViewportBounds,createSourceRowCache,createRowGeometry,createTextGeometry,createTracePageCache,createTraceSourceIndex} from '../rendering/trace-edges.mjs'
import {clipTraceViewport} from '../rendering/trace-viewport.mjs'
import {localTraceDirectionStates} from '../rendering/local-trace-directions.mjs'
import {setupProjectSettings} from '../services/project-settings.js'
import {readMigrationMode,readMigrationHistory,previewMigrationChange,applyMigrationChange,migrationModeKey} from '../state/gui-migration-mode.mjs'
import {setupAntecedentCoverage} from '../features/gap-review/antecedent-coverage.mjs'
import {createWorkspace,tabKey,resolveLayout} from '../components/multi-pane.mjs'
import {mountMultiPanePanel} from '../components/multi-pane-panel.mjs'
import {setupSplitLayout,setupCompareLayout,threePaneAvailable} from '../components/split-layout.mjs'
import {reconcileSourceRows,anchorPreviewWindow,linkedSpanFirstColumn,linkedSpanLastLine} from '../features/spec-rtl/source-window.mjs'
import {comparePresets,comparisonPreset,initialComparisonCheckpoint} from '../features/spec-rtl/compare-presets.mjs'
import {setupWorkNavigator} from '../components/navigator.js'
import {createHighlightJobs} from '../rendering/highlight-jobs.mjs'
import {createSourceLoadQueue,supersedesSourceRequest} from '../state/source-load-queue.mjs'
import {svWindowAnalysis,renderSvSlice,createSvSliceRenderer} from '../rendering/sv-lex.mjs'
import {prepareSvAnalysis} from '../rendering/sv-lex-jobs.mjs'
import {codeIndentGuides} from '../rendering/code-indent.mjs'
import {setupSvFolding} from '../rendering/sv-folding.mjs'
import {visibleFoldedSourceRows} from '../features/spec-rtl/source-window.mjs'
import {keepSelectionVisible} from '../state/keep-selection.mjs'
import {dirtyRowRuns,restoreSourceJump,validSourceJumpSpan,sourceJumpMatchesArtifact,changedHighlightRows,rtlPreviewMode,preferRtlEndpoint,comparisonSourceFile,verificationPreviewMode,candidatePreviewOwner,createSvContextCache,createDetachedWindowCache,slidingSourceFirst,renderSourceMetadataFailure,withPrimaryRange,includePrimaryPaint,primaryPaintSpan,createDefaultArtifactLookup,initialRequirement} from '../features/spec-rtl/source-window.mjs'
import {detachedSourceKey} from '../features/spec-rtl/source-window.mjs'
window.dispatchEvent(new Event('sael:modules-ready'))
const $ = id => document.getElementById(id)
let accessRevoked=false
const hydrationController=new AbortController()
window.addEventListener('sael:permission-revoked',()=>{
  accessRevoked=true
  hydrationController.abort()
  try{clearManualSessionDrafts(sessionStorage);clearReviewSessionDrafts(sessionStorage)}catch{}
  try{sessionStorage.removeItem('sael.source-reload')}catch{}
  window.history.replaceState(null,'',location.pathname+location.search)
  const panel=document.createElement('main');panel.className='permission-revoked'
  const heading=document.createElement('h1');heading.textContent='アクセス権限が失効しました'
  const message=document.createElement('p');message.textContent='表示中の内容を閉じました。再読み込みして接続を確認してください。'
  const reload=document.createElement('button');reload.textContent='再読み込み';reload.onclick=()=>location.reload()
  panel.setAttribute('role','alert');panel.append(heading,message,reload)
  document.body.replaceChildren(panel)
  // Late feature callbacks must not reinsert project content into the document.
  new MutationObserver(()=>{for(const child of [...document.body.childNodes])if(child!==panel)child.remove()})
    .observe(document.body,{childList:true})
  reload.focus()
},{once:true})
$('aux-toggle').addEventListener('click',()=>{
  const expanded=$('workspace').classList.toggle('aux-expanded')
  $('aux-toggle').setAttribute('aria-pressed',String(expanded))
  $('aux-toggle').textContent=expanded?'階層・接続情報を折り畳む':'階層・接続情報を展開'
})
let remoteEdgeContext=null,remoteEdgeRequest=null,remoteEdgeTimer=0,remoteEdgeKey='',remoteEdgeDirty=false
const edgeWindowRows=createSourceRowCache()
const tracePageCache=createTracePageCache()
let activeTraceIndex=null
function emitEdges(rtl,edges,resolve=null,pattern=null,index=null,directions=null){
  if(activeTraceIndex!==index)activeTraceIndex?.dispose()
  activeTraceIndex=index
  window.dispatchEvent(new CustomEvent('sael:trace-edges',{detail:{rtl,edges,resolve,pattern,directions,indexState:index?.state()}}))
}
function queueRemoteEdges(){
  remoteEdgeDirty=true
  // Coalesce scroll events while a request is in flight. Repeated aborts
  // otherwise starve the overlay whenever latency exceeds the timer delay.
  if(!remoteEdgeContext||remoteEdgeTimer||remoteEdgeRequest)return
  remoteEdgeTimer=setTimeout(async()=>{
    remoteEdgeTimer=0;remoteEdgeDirty=false
    const context=remoteEdgeContext,view=mounted.get('rtl'),pane=$('rtl')
    function clearViewport(){
      if(remoteEdgeKey){
        remoteEdgeRequest?.abort();remoteEdgeRequest=null;remoteEdgeKey='';emitEdges(true,[])
      }
    }
    if(!context||!view||view.art!==context.artifact||view.archiveFile){clearViewport();return}
    function visibleWindow(element,source){
      if(!source||source.archiveFile)return null
      const {rows,groups}=edgeWindowRows.get(source,element)
      const rect=element.getBoundingClientRect(),header=element.firstElementChild
      const clipped=clipTraceViewport(rect,{left:0,top:0,right:innerWidth,bottom:innerHeight})
      const bounds=sourceViewportBounds(clipped,header?.classList.contains('paging')?header.getBoundingClientRect():null)
      const lines=visibleLineWindow(rows,source.first,source.first+source.rows.length-1,bounds,192,true,true)
      return lines&&{...lines,groups,bounds,left:bounds.left-rect.left+element.scrollLeft}
    }
    const specView=mounted.get('spec'),specPane=$('spec')
    function viewport(){
      if(mounted.get('rtl')!==view||mounted.get('spec')!==specView)return null
      const rtl=visibleWindow(pane,view),spec=visibleWindow(specPane,specView)
      if(!rtl||!spec)return null
      const key=JSON.stringify([context.id,context.artifact,context.state,context.onlyAnchor,
        rtl.first,rtl.last,specView.art,spec.first,spec.last,
        rtl.left,spec.left,rtl.bounds.width,spec.bounds.width,
        rtl.clips,spec.clips])
      return {key,rtl,spec}
    }
    let current=viewport()
    if(!current){clearViewport();return}
    const {key,rtl:{first,last},spec}=current
    if(key===remoteEdgeKey)return
    remoteEdgeRequest?.abort()
    const controller=remoteEdgeRequest=new AbortController()
    // Only a published page owns remoteEdgeKey. A superseded response may
    // warm the cache, but must not suppress a later visit to the same lines.
    let signal
    function stillCurrent(){
      if(controller.signal.aborted||remoteEdgeContext!==context)return false
      current=viewport()
      if(current?.key!==key){
        remoteEdgeDirty=true
        return false
      }
      return true
    }
    try{
      const query=new URLSearchParams({artifact:context.artifact,first:String(first),last:String(last),state:context.state,
        grouped:'1',direct:'1'})
      if(context.onlyAnchor)query.set('onlyAnchor',context.onlyAnchor)
      if(context.traces)query.set('traces',context.traces)
      query.set('sourceArtifact',specView.art)
      query.set('sourceFirst',String(spec.first));query.set('sourceLast',String(spec.last))
      const excludedSource=new Set(),excludedDest=new Set()
      const visibilityByPane=[new Map(),new Map()]
      let measure,measureNode
      function visible(anchor,index){
        const {groups:rows,bounds}=index?current.rtl:current.spec
        const visibility=visibilityByPane[index]
        if(visibility.has(anchor.id))return visibility.get(anchor.id)
        let result=false
        for(const row of visibleSpanElements(rows.get(anchor.artifact)||[],anchor.snapshot.span,bounds,measure)){
          if(sourceRangePoint(row,anchor.snapshot.span,bounds,index?'left':'right',measureNode)){result=true;break}
        }
        visibility.set(anchor.id,result)
        return result
      }
      let edges
      // A bounded server window may contain anchors clipped by horizontal
      // scrolling. Ask for the next endpoints only when the window overflowed.
      for(let attempt=0;attempt<8;attempt++){
        if(excludedSource.size)query.set('excludeSource',[...excludedSource].join(','))
        if(excludedDest.size)query.set('excludeDest',[...excludedDest].join(','))
        const url=browse+'impact-edges/'+context.id+'?'+query
        edges=tracePageCache.get(url)
        if(!edges){
          signal??=globalThis.AbortSignal?.any&&globalThis.AbortSignal?.timeout
            ?AbortSignal.any([controller.signal,AbortSignal.timeout(15000)]):controller.signal
          const response=await fetch(url,{signal})
          if(!response.ok)throw Error('Trace edges unavailable')
          const body=await response.text()
          edges=JSON.parse(body)
          if(controller.signal.aborted)return
          tracePageCache.set(url,edges,body.length)
          if(!stillCurrent())return
          // A scroll during the fetch may translate all rows even when the
          // same line window remains visible. Only reuse synchronous reads.
          measure=null
        }
        if(!edges.overflow)break
        if(!measure){measure=createRowGeometry();measureNode=createTextGeometry()}
        let added=0
        for(const group of edges.groups){
          for(const [anchors,set,index] of [[group.sources,excludedSource,0],[group.destinations,excludedDest,1]]){
            for(const anchor of anchors)if(set.size<32&&[...set,anchor.id].join(',').length<=4096&&
              !set.has(anchor.id)&&!visible(anchor,index)){
              set.add(anchor.id);added++
            }
          }
        }
        if(!added||attempt===7)break
      }
      remoteEdgeKey=key
      emitEdges(true,edges)
    }catch{
      if(stillCurrent()){
        remoteEdgeKey='';emitEdges(true,[])
        window.dispatchEvent(new CustomEvent('sael:trace-index-state',{detail:{pending:0,error:true,retryable:true}}))
      }
    }finally{
      if(remoteEdgeRequest===controller){
        remoteEdgeRequest=null
        if(remoteEdgeDirty)queueRemoteEdges()
      }
    }
  },50)
}
window.addEventListener('sael:trace-retry',()=>{
  remoteEdgeKey=''
  queueRemoteEdges()
})
function setRemoteEdges(context){
  const prior=remoteEdgeContext
  if(prior&&context&&prior.id===context.id&&prior.artifact===context.artifact&&prior.state===context.state&&prior.onlyAnchor===context.onlyAnchor&&prior.traces===context.traces){
    queueRemoteEdges();return
  }
  remoteEdgeRequest?.abort();remoteEdgeRequest=null
  clearTimeout(remoteEdgeTimer);remoteEdgeTimer=0;remoteEdgeDirty=false
  remoteEdgeContext=context;remoteEdgeKey=''
  if(context){emitEdges(true,[]);queueRemoteEdges()}
}
const edgeScrollLeft=new WeakMap()
let horizontalEdgeTimer=0
document.addEventListener('scroll',event=>{
  const pane=event.target
  if(!['rtl','spec'].includes(pane?.id))return
  const previous=edgeScrollLeft.get(pane)??0
  edgeScrollLeft.set(pane,pane.scrollLeft)
  if(previous!==pane.scrollLeft){
    clearTimeout(horizontalEdgeTimer)
    horizontalEdgeTimer=setTimeout(queueRemoteEdges,120)
  }else queueRemoteEdges()
},true)
window.addEventListener('resize',queueRemoteEdges)
window.addEventListener('sael:split-orientation',queueRemoteEdges)
const candidateState=document.createElement('small')
candidateState.className='candidate-state'
candidateState.textContent='未承認候補'
candidateState.hidden=true
$('right-file').after(candidateState)
$('candidate-preview').title='未承認のRTL・検証コード候補を比較表示します'
function showCandidateBadge(anchor){
  candidateState.hidden=!anchor
  if(anchor){
    candidateState.textContent='未承認候補 · L'+anchor.snapshot.span.startLine
    candidateState.title=db.get(anchor.artifact)?.path||''
  }
}
function showMissingComparison(pane,{message,kinds,label,hasCandidate}){
  const text=document.createElement('p');text.textContent=message
  const pick=document.createElement('button');pick.textContent=label+' ファイルを選択'
  pick.onclick=async()=>{const owner=current.id,file=await artifactTabs.pickFile(kinds)
    if(!file||current.id!==owner)return
    if(kinds.includes(file.artifactKind))artifactTabs.openFile(file.id,1)
    else $('notice').textContent=label+' ファイルを選択してください。'}
  pane.replaceChildren(text,pick)
  if(hasCandidate){const candidate=document.createElement('button');candidate.textContent='候補 '+label+' を表示（未承認）'
    candidate.onclick=()=>$('candidate-preview').click();pane.append(candidate)}
}
setupLinkOverlay()
const anchorScrollSync=setupAnchorScrollSync($('anchor-scroll-sync'),[$('spec'),$('rtl')])
const resolveScrollAnchor=createScrollAnchorResolver({onReady:anchors=>{
  if(!raw||leftPattern||leftRtlFollow||specTabs.current||spec(current)!==anchors)return
  preserveSpecScroll=true;preserveRTLScroll=true;render()
}})
$('index-preview-open').onclick=async()=>{
  try{
    const {openIndexPreview}=await import('../services/index-preview.mjs')
    await openIndexPreview()
  }catch(error){$('notice').textContent=error.message}
}
const esc = s => String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('\"','&quot;')
let worker
let initialIndexJob=null
function indexProgressText(progress){
  if(!progress)return ''
  const labels={records:'関連データ',sources:'原文',checks:'整合性検査',browse:'表示索引'}
  const count=progress.total==null?progress.completed:
    progress.completed+'/'+progress.total
  return (labels[progress.phase]||progress.phase)+' '+count.toLocaleString()
}
const snapshot=await new Promise(resolve=>{
  let idleTimer
  const armIdleTimer=()=>{
    clearTimeout(idleTimer)
    idleTimer=setTimeout(()=>{
      worker.terminate()
      resolve({error:'worker_timeout',message:'索引の応答が停止しました。再読み込みして再試行してください。'})
    },30000)
  }
  armIdleTimer()
  const onMessage=e=>{
    if(e.data.error==='worker'){failed();return}
    if(e.data.indexing){
      armIdleTimer()
      $('index-preview-open').hidden=false
      initialIndexJob=e.data
      $('fresh').hidden=false
      $('fresh').textContent=e.data.state==='cancelling'?'索引を停止しています…':'索引をキャンセル'
      $('status').textContent='索引中… '+indexProgressText(e.data.progress)
      $('fresh').onclick=async()=>{
        if(!initialIndexJob||initialIndexJob.state==='cancelling')return
        try{
          const response=await fetch('/api/v1/index/cancel',{method:'POST',headers:{
            'Content-Type':'application/json','X-SAEL-Session':initialIndexJob.session||'',
            'X-SAEL-Confirm':'yes'},body:JSON.stringify({jobId:initialIndexJob.jobId})})
          if(!response.ok)throw Error('索引をキャンセルできません。')
          initialIndexJob.state='cancelling';$('fresh').textContent='索引を停止しています…'
        }catch(error){$('notice').textContent=error.message}
      }
      return
    }
    clearTimeout(idleTimer)
    // Later worker failures cannot safely replay in-flight UI requests.
    worker.onerror=()=>{
      $('notice').textContent='索引との接続が失われました。ビューを再読み込みしてください。'
      $('fresh').hidden=false
      $('fresh').textContent='ビューを再読み込み'
      $('fresh').onclick=()=>location.reload()
    }
    resolve(e.data)
  }
  let attempts=0
  const failed=()=>{
    worker?.terminate()
    if(attempts<3){
      armIdleTimer()
      setTimeout(start,attempts*120)
      return
    }
    clearTimeout(idleTimer)
    resolve({error:'worker',message:'索引の取得に失敗しました。再読み込みしてください。'})
  }
  function start(){
    attempts++
    try{
      const early=window.__saelCatalogStartup
      if(early){
        delete window.__saelCatalogStartup
        early.detach()
        worker=early.worker
        worker.addEventListener('message',onMessage)
        worker.onerror=failed
        if(early.failed){failed();return}
        for(const event of early.messages)onMessage(event)
        early.messages.length=0
        return
      }
      worker=new Worker('/workers/graph.js',{type:'module'})
      worker.addEventListener('message',onMessage)
      worker.onerror=failed
      worker.postMessage('build')
    }catch{failed()}
  }
  start()
})
if(snapshot.error){
  // Source preview remains usable after a failed or canceled initial index.
  $('index-preview-open').hidden=false
  $('notice').textContent=snapshot.error==='index_canceled'?
    '索引をキャンセルしました。公開snapshotは変更されていません。再試行できます。':
    snapshot.message||'データを取得できません。サーバーとファイルを確認してください。'
  $('fresh').hidden=false;$('fresh').textContent='索引を再試行';$('fresh').onclick=()=>location.reload()
  throw Error(snapshot.error)
}
$('index-preview-open').hidden=false
const {records,page:wirePage,outgoing,incoming,observedByCheckpoint,approvedVerificationByCheckpoint,spans}=snapshot
const firstRequirement=initialRequirement(records)
// Start the default comparison window before catalog hydration. The returned
// approved anchor identifies the actual RTL window to warm.
const startupReads=new Map()
let startupWindow=null
if(snapshot.windowed&&!location.hash){
  const requirement=firstRequirement
  const sourcePage=sourcePageForViewport(wirePage,window.innerHeight)
  const warm=(file,line)=>{
    if(!file||!Number.isInteger(line)||!Number.isInteger(file.lines))return
    const first=sourceWindowFirst(line,file.lines,sourcePage)
    const url='/api/lines/'+file.id+'/'+file.hash+'/'+first
    if(!startupReads.has(url))startupReads.set(url,fetch(url).then(async response=>
      response.ok?{status:response.status,rows:await response.json()}:null).catch(()=>null))
  }
  const sourceFiles=new Map(records.filter(r=>r.kind==='Artifact').map(r=>[r.id,r]))
  const fileFor=id=>sourceFiles.get(id)
  const preview=requirement?.sourcePreview
  if(preview?.valid)warm(fileFor(preview.artifact),preview.snapshot?.span?.startLine)
  if(requirement){
    const id=requirement.id
    const promise=fetch('/api/browse/'+snapshot.snapshotId+'/window/'+id+'?compact=1')
      .then(async response=>{
        if(!response.ok)return null
        const data=await response.json()
        // Small windows contain explicit traces and anchors instead of an
        // aggregate impact page. Warm only an approved direct RTL target.
        const anchors=new Map(data.records.filter(r=>r.kind==='Anchor').map(r=>[r.id,r]))
        const anchor=data.impact?.value?.followAnchor||data.records
          .filter(r=>r.kind==='Trace'&&r.from.id===id&&r.relation==='implemented_by'&&r.reviewState==='approved')
          .flatMap(r=>(r.anchors||[]).map(ref=>anchors.get(ref.anchorId)))
          .filter(a=>a?.valid&&fileFor(a.artifact)?.artifactKind==='rtl')
          .sort((a,b)=>(fileFor(a.artifact)?.path||'').localeCompare(fileFor(b.artifact)?.path||'')||
            a.snapshot.span.startLine-b.snapshot.span.startLine||
            a.snapshot.span.startColumn-b.snapshot.span.startColumn||a.id.localeCompare(b.id))[0]
        if(anchor?.valid)warm(fileFor(anchor.artifact),anchor.snapshot?.span?.startLine)
        return data
      }).catch(()=>null)
    startupWindow={id,promise}
  }
}
// Keep a smaller DOM window than the wire page. Overlap keeps scroll
// transitions smooth while avoiding hundreds of nodes on each source jump.
const viewportSourcePage=()=>sourcePageForViewport(wirePage,window.innerHeight)
let page=viewportSourcePage(), sourceStep=sourceWindowStep(page)
const currentSourcePage=()=>page
const sourceContextKey='sael:source-context:'+snapshot.projectId+':'+snapshot.profileId
const contextKinds=new Set(['rtl','sva','checker','test','uvm'])
const contextControl=$('source-context')
let sourceContext=0
try{
  const stored=Number(localStorage.getItem(sourceContextKey)||0)
  if([0,3,8,15].includes(stored))sourceContext=stored
}catch{}
contextControl.value=String(sourceContext)
contextControl.onchange=()=>{
  sourceContext=Number(contextControl.value)
  try{localStorage.setItem(sourceContextKey,String(sourceContext))}catch{}
  for(const id of ['spec','rtl','verification']){
    const pane=$(id), row=pane.querySelector('.row mark')?.closest('.row')
    if(row&&contextKinds.has(mounted.get(id)?.file.artifactKind)&&pane.getClientRects().length)
      centerPane(pane,row,pane.firstElementChild?.classList.contains('paging'),
        ()=>pane.contains(row),sourceContext)
  }
}
// The guided entry point is optional. Both modes use the same comparison and records.
const migrationStorage={getItem:key=>localStorage.getItem(key),setItem:(key,value)=>localStorage.setItem(key,value)}
const migrationProject=snapshot.projectId,migrationProfile=snapshot.profileId||'default'
let migrationMode=readMigrationMode(migrationStorage,migrationProject,migrationProfile)
function applyMigrationMode(){
  const guided=migrationMode==='guided'
  $('workflow-navigator-open').hidden=!guided
  $('engineering-categories').hidden=!guided
}
applyMigrationMode()
setupProjectSettings(snapshot,{
  getMode:()=>migrationMode,
  history:()=>readMigrationHistory(migrationStorage,migrationProject,migrationProfile),
  getStoredMode:()=>readMigrationMode(migrationStorage,migrationProject,migrationProfile),
  storageKey:migrationModeKey(migrationProject,migrationProfile),
  preview:(mode,rollback=false)=>{
    const plan=previewMigrationChange(migrationStorage,migrationProject,migrationProfile,mode,rollback)
    return plan?.from===migrationMode?plan:null
  },
  apply:plan=>{
    if(plan?.from!==migrationMode||!applyMigrationChange(migrationStorage,migrationProject,migrationProfile,plan))return false
    migrationMode=plan.to;applyMigrationMode();return true
  },
  applyStored:()=>{
    migrationMode=readMigrationMode(migrationStorage,migrationProject,migrationProfile)
    applyMigrationMode();return true
  }
})
const ensureRelationMap=createLazyFeature(async()=>{
  const {setupRelationMap}=await import('../features/spec-rtl/relation-map.js')
  return setupRelationMap()
})
const ensureSourceDiff=createLazyFeature(async()=>{
  const {setupSourceDiff}=await import('../features/spec-rtl/source-diff.js')
  return setupSourceDiff(snapshot,worker,({patternId,requirementId,checkpointId})=>
    openCatalogItem(patternId,{requirementId,checkpointId}),id=>db.get(id))
})
bindLazyButton($('diff-open'),ensureSourceDiff,error=>{$('notice').textContent=error.message})
document.addEventListener('sael:trace-diff',async event=>{
  try{(await ensureSourceDiff()).openTrace(event.detail)}
  catch(error){$('notice').textContent=error.message}
})
const columnDialog=document.createElement('dialog')
columnDialog.setAttribute('aria-label','原文の列表示')
columnDialog.innerHTML='<header><strong>原文の列表示</strong><button data-close>閉じる</button></header>'+
  '<form><label>開始列 <input type="number" min="1" required value="1"></label><button>移動</button></form>'+
  '<p role="status"></p><pre></pre><nav aria-label="原文の列移動"><button type="button" data-prev>前の列</button><button type="button" data-next>次の列</button></nav>'
document.body.append(columnDialog)
const linkedColumnPanels=new Map(['spec','rtl'].map(id=>{
  const panel=document.createElement('aside')
  panel.className='linked-column-panel'
  panel.setAttribute('aria-label','関連する原文の列')
  panel.hidden=true
  $(id).before(panel)
  return [id,panel]
}))
const linkedColumnRequests=new Map()
async function showLinkedColumn(panel,file,line,span,signal,isCurrent){
  panel.hidden=false
  let ticket=0
  async function show(start,sourceLine=line){
    const current=++ticket
    panel.textContent='関連列を読み込み中…'
    try{
      const query=new URLSearchParams({artifact:file.id,hash:file.hash,line:String(sourceLine),column:String(start)})
      const response=await fetch('/api/v1/source-columns?'+query,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('column')
      const data=await response.json()
      if(signal.aborted||!isCurrent()||current!==ticket)return
      const {parts:[before,selected,after],previous,next}=linkedColumnPage(data.text,start,span,sourceLine)
      const label=document.createElement('small'), pre=document.createElement('pre'), mark=document.createElement('mark')
      label.textContent=file.path+' · L'+sourceLine+' · 列 '+start+' からの抜粋'
      mark.textContent=selected
      pre.append(document.createTextNode(before),mark,document.createTextNode(after))
      const navigation=document.createElement('nav')
      navigation.setAttribute('aria-label','関連範囲の行と列')
      panel.replaceChildren(label,navigation,pre)
      const pages=[['前の行',sourceLine>span.startLine?linkedSpanFirstColumn(span,sourceLine-1):null,sourceLine-1],
        ['前の列',previous,sourceLine],['次の列',next,sourceLine],
        ['次の行',sourceLine<linkedSpanLastLine(span)?1:null,sourceLine+1]]
      for(const [name,position,destination] of pages){
        if(position===null)continue
        const button=document.createElement('button');button.textContent=name
        button.onclick=()=>show(position,destination);navigation.append(button)
      }
      panel.scrollTop=0
    }catch(error){
      if(!signal.aborted&&isCurrent()&&current===ticket){
        panel.textContent='関連列を取得できませんでした。'
        const retry=document.createElement('button');retry.textContent='再試行';retry.onclick=()=>show(start,sourceLine);panel.append(retry)
      }
    }
  }
  await show(linkedSpanFirstColumn(span,line))
}
let columnRequest=null, columnFile=null, columnLine=1, columnStart=1, columnNext=null, columnSelection=null
function paintColumns(text,spans,line,start){
  const chars=Array.from(text), end=start+chars.length, ranges=[]
  for(const span of spans){
    const a=Math.max(start,span.startLine===line?span.startColumn:1)
    const b=Math.min(end,span.endLine===line?span.endColumn:end)
    if(a<b)ranges.push([a,b])
  }
  ranges.sort((a,b)=>a[0]-b[0])
  const merged=[]
  for(const range of ranges){
    const last=merged[merged.length-1]
    if(last&&range[0]<=last[1])last[1]=Math.max(last[1],range[1])
    else merged.push(range)
  }
  const fragment=document.createDocumentFragment()
  let cursor=start
  const part=(a,b)=>chars.slice(a-start,b-start).join('')
  for(const [a,b] of merged){
    fragment.append(document.createTextNode(part(cursor,a)))
    const mark=document.createElement('mark')
    mark.textContent=part(a,b)
    fragment.append(mark);cursor=b
  }
  fragment.append(document.createTextNode(part(cursor,end)))
  columnDialog.querySelector('pre').replaceChildren(fragment)
}
async function showColumns(start){
  columnNext=null
  columnDialog.querySelector('[data-prev]').disabled=true
  columnDialog.querySelector('[data-next]').disabled=true
  columnRequest?.abort()
  const controller=new AbortController()
  columnRequest=controller
  const status=columnDialog.querySelector('[role=status]')
  status.textContent='読み込み中…'
  try{
    const query=new URLSearchParams({artifact:columnFile.id,hash:columnFile.hash,line:String(columnLine),column:String(start)})
    const response=await fetch('/api/v1/source-columns?'+query,{signal:controller.signal,
      headers:{'X-SAEL-Session':snapshot.session||''}})
    if(!response.ok)throw Error('指定列を取得できません。')
    const data=await response.json()
    if(controller.signal.aborted)return
    let spans=[]
    if(columnSelection?.remote){
      const params=new URLSearchParams({artifact:columnFile.id,first:String(columnLine),last:String(columnLine),
        columnFirst:String(start),columnLast:String(start+4096)})
      const res=await fetch(rangeUrl(columnSelection.remote,params),{signal:controller.signal})
      if(!res.ok)throw Error('選択範囲を取得できません。')
      spans=(await res.json()).map(a=>a.snapshot.span)
    }else if(columnSelection){
      const {index,active}=columnSelection
      spans=(index?columnHighlights(index,columnLine,start,start+4096):
        active.filter(a=>{
          const s=a.snapshot.span
          return s.startLine<=columnLine&&s.endLine>=columnLine&&
            (s.startLine<columnLine||s.startColumn<start+4096)&&(s.endLine>columnLine||s.endColumn>start)
        })).map(a=>a.snapshot.span)
    }
    if(searchHighlight?.artifact===columnFile.id&&spanTouchesLine(searchHighlight.span,columnLine))
      spans.push(searchHighlight.span)
    if(controller.signal.aborted)return
    columnStart=start;columnNext=data.next
    columnDialog.querySelector('input').value=start
    paintColumns(data.text,spans,columnLine,start)
    status.textContent=columnFile.path+' · L'+columnLine+' · 列 '+start
    columnDialog.querySelector('[data-prev]').disabled=start===1
    columnDialog.querySelector('[data-next]').disabled=!columnNext
  }catch(error){if(error.name!=='AbortError')status.textContent=error.message}
}
columnDialog.querySelector('[data-close]').onclick=()=>columnDialog.close()
columnDialog.onclose=()=>columnRequest?.abort()
columnDialog.querySelector('form').onsubmit=e=>{e.preventDefault();showColumns(Number(columnDialog.querySelector('input').value))}
columnDialog.querySelector('[data-prev]').onclick=()=>showColumns(Math.max(1,columnStart-4096))
columnDialog.querySelector('[data-next]').onclick=()=>{if(columnNext)showColumns(columnNext)}
setupHierarchy($('topology'),snapshot.snapshotId,snapshot.session,(artifact,line)=>{
  rightKind='rtl';follow=false;assertions=false
  render();load('rtl',artifact,[],line)
},snapshot.profileId)
const profileHierarchy=document.createElement('button')
profileHierarchy.textContent='プロファイル階層'
profileHierarchy.hidden=!(snapshot.profile?.topModules||[]).length
$('aux-toggle').after(profileHierarchy)
const signalFlowButton=document.createElement('button')
signalFlowButton.textContent='信号・データフロー追跡'
profileHierarchy.after(signalFlowButton)
bindLazyButton(signalFlowButton,async()=>{
  const {setupSignalDataflow}=await import('../features/waveform/signal-dataflow-workbench.mjs')
  setupSignalDataflow({button:signalFlowButton,context:()=>snapshot,request:fetch,
    openWaveSignal:args=>ensureWaveform().then(view=>view.openSignal(args)),openSource:async span=>{
    if(span.span){
      const file=filesById.get(span.artifactId)
      if(!file?.hash)throw Error('原文の版を確認できません。')
      window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact:file.id,span:span.span}}))
      return
    }
    const file=filesById.get(span.artifactId)
    if(!file?.hash)throw Error('原文の版を確認できません。')
    const params=new URLSearchParams({snapshot:snapshot.snapshotId,artifact:file.id,offset:String(span.start),version:file.hash})
    const response=await fetch('/api/v1/preview-position?'+params,{headers:{'X-SAEL-Session':snapshot.session||''}})
    if(!response.ok)throw Error('原文位置を取得できません。')
    const {line,column}=await response.json()
    window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact:file.id,search:true,
      span:{startLine:line,startColumn:column,endLine:line,endColumn:column+1}}}))
  }})
},error=>{$('notice').textContent=error.message})
profileHierarchy.onclick=()=>{
  const dialog=document.createElement('dialog'), panel=document.createElement('div')
  dialog.setAttribute('aria-label','プロファイル階層')
  const close=document.createElement('button');close.textContent='閉じる';close.onclick=()=>dialog.close()
  const explorer=document.createElement('div');explorer.className='hierarchy-explorer'
  panel.append(explorer);dialog.append(close,panel);document.body.append(dialog)
  setupHierarchy(panel,snapshot.snapshotId,snapshot.session,(artifact,line)=>{
    dialog.close();rightKind='rtl';follow=false;assertions=false;render();load('rtl',artifact,[],line)
  },snapshot.profileId)
  dialog.onclose=()=>dialog.remove();dialog.showModal()
  // Each configured top is independently selectable even without Component records.
  for(const top of snapshot.profile.topModules){
    const button=document.createElement('button');button.dataset.exploreModule=top
    button.textContent=top+' の周辺階層';panel.insertBefore(button,explorer)
  }
}
const files=records.filter(r=>r.kind==='Artifact')
// Snapshot-owned index reused by source navigation and workspace restoration.
const filesById=new Map(files.map(file=>[file.id,file]))
const diagnosticsButton=document.createElement('button')
diagnosticsButton.textContent='索引・契約診断'
$('project-open').before(diagnosticsButton)
bindLazyButton(diagnosticsButton,async()=>{
  const {setupDiagnostics}=await import('../components/diagnostics.mjs')
  setupDiagnostics(diagnosticsButton,{request:fetch,snapshot,
    canOpen:id=>['Requirement','VerificationPattern','Artifact'].includes((db.get(id)||known.get(id))?.kind),
    open:async id=>{
      await openCatalogItem(id)
    }})
},error=>{$('notice').textContent=error.message})
const configurationButton=document.createElement('button')
configurationButton.textContent='構成差分'
diagnosticsButton.before(configurationButton)
bindLazyButton(configurationButton,async()=>{
  const {setupConfigurationContract}=await import('../features/contracts/configuration-contract.mjs')
  setupConfigurationContract(configurationButton,{request:fetch,snapshot})
},error=>{$('notice').textContent=error.message})
const interruptButton=document.createElement('button')
interruptButton.textContent='割込み契約'
diagnosticsButton.before(interruptButton)
bindLazyButton(interruptButton,async()=>{
  const {setupInterruptContract}=await import('../features/contracts/interrupt-contract.mjs')
  setupInterruptContract(interruptButton,{request:fetch,snapshot,onAnchor:id=>
    window.dispatchEvent(new CustomEvent('sael:anchor-jump',{detail:{id}}))})
},error=>{$('notice').textContent=error.message})
const powerButton=document.createElement('button')
powerButton.textContent='電力契約'
diagnosticsButton.before(powerButton)
bindLazyButton(powerButton,async()=>{
  const {setupPowerContract}=await import('../features/contracts/power-contract.mjs')
  setupPowerContract(powerButton,{request:fetch,snapshot,onAnchor:id=>
    window.dispatchEvent(new CustomEvent('sael:anchor-jump',{detail:{id}}))})
},error=>{$('notice').textContent=error.message})
const datapathNumericButton=document.createElement('button')
datapathNumericButton.textContent='データパス数値'
diagnosticsButton.before(datapathNumericButton)
bindLazyButton(datapathNumericButton,async()=>{
  const {setupDatapathNumeric}=await import('../features/contracts/datapath-numeric.mjs')
  setupDatapathNumeric(datapathNumericButton,{request:fetch,snapshot})
},error=>{$('notice').textContent=error.message})
const fsmContractButton=document.createElement('button')
fsmContractButton.textContent='FSM'
diagnosticsButton.before(fsmContractButton)
let fsmReady=false, fsmInitialization
function initializeFsm(){
  if(!fsmInitialization)fsmInitialization=(async()=>{
  const {setupFsmContract}=await import('../features/contracts/fsm-contract.mjs')
  setupFsmContract(fsmContractButton,{request:fetch,snapshot,
    currentSnapshot:()=>snapshot.snapshotId,currentProfile:()=>snapshot.profileId})
  fsmReady=true
  })().catch(error=>{fsmInitialization=null;throw error})
  return fsmInitialization
}
bindLazyButton(fsmContractButton,initializeFsm,error=>{$('notice').textContent=error.message})
let fsmReturnContext=null
const fsmReturnButton=document.createElement('button')
fsmReturnButton.textContent='FSM 選択へ戻る';fsmReturnButton.hidden=true
fsmContractButton.after(fsmReturnButton)
fsmReturnButton.onclick=()=>{
  if(!fsmReturnContext||fsmReturnContext.snapshotId!==snapshot.snapshotId||fsmReturnContext.profileId!==snapshot.profileId){
    fsmReturnContext=null;fsmReturnButton.hidden=true;return
  }
  window.dispatchEvent(new CustomEvent('sael:fsm-reveal',{detail:fsmReturnContext}))
}
window.addEventListener('sael:fsm-reveal',async event=>{
  if(fsmReady)return
  try{
    await initializeFsm()
    window.dispatchEvent(new CustomEvent('sael:fsm-reveal',{detail:event.detail}))
  }catch(error){$('notice').textContent=error.message}
})
const rasContractButton=document.createElement('button')
rasContractButton.textContent='RAS'
diagnosticsButton.before(rasContractButton)
bindLazyButton(rasContractButton,async()=>{
  const {setupRasContract}=await import('../features/contracts/ras-contract.mjs')
  setupRasContract(rasContractButton,{request:fetch,snapshot,onAnchor:id=>
    window.dispatchEvent(new CustomEvent('sael:anchor-jump',{detail:{id}}))})
},error=>{$('notice').textContent=error.message})
window.addEventListener('sael:anchor-jump',event=>{
  openAnalysisAnchor(event.detail.id)
})
window.addEventListener('sael:fsm-select',async event=>{
  const {anchors=[],targetKind,snapshotId,profileId,fsmId,kind,id:selectionId}=event.detail||{}
  const current=()=>snapshotId===snapshot.snapshotId&&profileId===snapshot.profileId
  if(!current())return
  const kinds=targetKind==='rtl'?['rtl']:targetKind==='verification'?['test','uvm','sva','checker']:['spec']
  const matches=[]
  for(const id of new Set(anchors)){
    if(snapshot.windowed&&!db.get(id)&&known.has(id)){
      try{await fetchWindow(id,new AbortController().signal)}catch{continue}
    }
    if(!current())return
    const anchor=db.get(id)||known.get(id),artifact=anchor&&(db.get(anchor.artifact)||known.get(anchor.artifact))
    if(anchor?.kind==='Anchor'&&anchor.valid&&kinds.includes(artifact?.artifactKind)){
      matches.push({id,artifact})
    }
  }
  const open=id=>{
    if(!current())return
    if(fsmId&&selectionId&&kind){
      fsmReturnContext={snapshotId,profileId,fsmId,kind,id:selectionId,anchorId:id}
      fsmReturnButton.hidden=false
    }
    window.dispatchEvent(new CustomEvent('sael:anchor-jump',{detail:{id}}))
  }
  if(matches.length===1){open(matches[0].id);return}
  if(matches.length>1){
    const dialog=document.createElement('dialog'),title=document.createElement('h3')
    title.textContent='開く原文の根拠を選択';dialog.append(title)
    for(const {id,artifact} of matches){
      const button=document.createElement('button')
      button.textContent=id+' · '+(artifact.path||artifact.id)
      button.onclick=()=>{dialog.close();open(id)};dialog.append(button)
    }
    const close=document.createElement('button');close.textContent='閉じる';close.onclick=()=>dialog.close()
    dialog.append(close);document.body.append(dialog);dialog.onclose=()=>dialog.remove();dialog.showModal();return
  }
  $('notice').textContent='選択したFSMに対応する原文の根拠が見つかりません。'
})
const addressSpaceButton=document.createElement('button')
addressSpaceButton.textContent='アドレス空間'
diagnosticsButton.before(addressSpaceButton)
bindLazyButton(addressSpaceButton,async()=>{
  const {setupAddressSpace}=await import('../features/contracts/address-space.mjs')
  setupAddressSpace(addressSpaceButton,{request:fetch,snapshot,jump:openAnalysisAnchor})
},error=>{$('notice').textContent=error.message})
const clockResetButton=document.createElement('button')
async function openAnalysisAnchor(ref){
  if(snapshot.windowed&&!db.get(ref)&&known.has(ref)){
    try{await fetchWindow(ref,new AbortController().signal)}catch{}
  }
  const anchor=db.get(ref)||known.get(ref)
  if(anchor?.kind!=='Anchor'||!anchor.valid){
    $('notice').textContent='根拠anchorを解決できません: '+ref;return false
  }
  window.dispatchEvent(new CustomEvent('sael:source-jump',{
    detail:{artifact:anchor.artifact,span:anchor.snapshot.span,search:true,relatedIds:[ref]}}))
  return true
}
const waitCyclesButton=document.createElement('button')
const hwfwButton=document.createElement('button')
hwfwButton.id='hwfw-consistency-open';hwfwButton.textContent='HW/FW レジスタ照合'
$('ai-open').before(hwfwButton)
bindLazyButton(hwfwButton,async()=>{
  const {setupHwfw}=await import('../features/contracts/hwfw-consistency.mjs')
  setupHwfw(hwfwButton,{request:fetch,snapshot,jump:openAnalysisAnchor})
},error=>{$('notice').textContent=error.message})
waitCyclesButton.textContent='待ち依存・循環'
waitCyclesButton.id='wait-cycles-open'
$('ai-open').before(waitCyclesButton)
bindLazyButton(waitCyclesButton,async()=>{
  const {setupWaitCycles}=await import('../features/contracts/wait-cycles.mjs')
  setupWaitCycles(waitCyclesButton,{request:fetch,snapshot,jump:openAnalysisAnchor})
},error=>{$('notice').textContent=error.message})
clockResetButton.textContent='クロックドメイン'
diagnosticsButton.before(clockResetButton)
bindLazyButton(clockResetButton,async()=>{
  const {setupClockResetDomain}=await import('../features/contracts/clock-reset-domain.mjs')
  setupClockResetDomain(clockResetButton,{request:fetch,snapshot,jump:(kind,ref)=>{
    if(kind==='source'){openAnalysisAnchor(ref);return}
    const file=kind==='declaration'?files.find(f=>f.id===ref||f.path===ref):null
    if(!file){$('notice').textContent='リンク先を解決できません: '+ref;return}
    window.dispatchEvent(new CustomEvent('sael:source-jump',{
      detail:{artifact:file.id,search:true}}))
  }})
},error=>{$('notice').textContent=error.message})
const coherencyButton=document.createElement('button')
coherencyButton.textContent='コヒーレンシ'
diagnosticsButton.before(coherencyButton)
bindLazyButton(coherencyButton,async()=>{
  const {setupCoherency}=await import('../features/contracts/coherency-contract.mjs')
  setupCoherency(coherencyButton,{request:fetch,snapshot,jump:openAnalysisAnchor})
},error=>{$('notice').textContent=error.message})
const orderingButton=document.createElement('button')
orderingButton.textContent='Transaction Ordering'
diagnosticsButton.before(orderingButton)
bindLazyButton(orderingButton,async()=>{
  const {setupTransactionOrdering}=await import('../features/contracts/transaction-ordering-workbench.mjs')
  setupTransactionOrdering(orderingButton,{request:fetch,snapshot,onAnchor:openAnalysisAnchor})
},error=>{$('notice').textContent=error.message})
let ensureWaveform=null
const timelineButton=document.createElement('button')
timelineButton.textContent='Transactionタイムライン'
diagnosticsButton.before(timelineButton)
bindLazyButton(timelineButton,async()=>{
  const {setupTransactionTimeline}=await import('../features/waveform/transaction-timeline.mjs')
  setupTransactionTimeline(timelineButton,{request:fetch,snapshot,
    getSelection:()=>selectionContext.value().temporal,
    onSelection:value=>{
      publishSelectionContext(selectionContext.setTemporal(value),{originPaneId:'timeline',interactionKind:'user'})
      recordView(lastJump)
    },jump:async(kind,ref)=>{
    try{
      if(kind==='wave'){
        const file=files.find(f=>f.id===ref||f.path===ref)
        const viewer=await ensureWaveform()
        if(!file||!viewer?.openFile(file.id))throw Error('波形を解決できません: '+ref)
      }else if(kind==='pattern'){
        if(snapshot.windowed&&!db.get(ref))await fetchWindow(ref)
        const pattern=db.get(ref)||known.get(ref)
        const owner=pattern?.requirements?.[0]
        if(pattern?.kind!=='VerificationPattern'||!owner||!await openCatalogItem(owner)||!await selectCatalogPattern(ref,owner))
          throw Error('検証パタンを解決できません: '+ref)
      }else if(!await openAnalysisAnchor(ref)){
        const file=files.find(f=>f.id===ref||f.path===ref)
        if(!file)throw Error('リンク先を解決できません: '+ref)
        window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact:file.id,search:true}}))
      }
      return true
    }catch(error){$('notice').textContent=error.message;throw error}
  }})
},error=>{$('notice').textContent=error.message})
const uvmEnvironmentSource=files.find(f=>f.artifactKind==='uvm'&&/\.svh?$/i.test(f.path))||files.find(f=>f.artifactKind==='test'&&/\.svh?$/i.test(f.path))
if(uvmEnvironmentSource){
  const uvmEnvironmentButton=document.createElement('button')
  uvmEnvironmentButton.textContent='UVM環境'
  uvmEnvironmentButton.id='uvm-environment-open'
  diagnosticsButton.before(uvmEnvironmentButton)
  bindLazyButton(uvmEnvironmentButton,async()=>{
    const {setupUvmEnvironment}=await import('../features/contracts/uvm-environment.mjs')
    setupUvmEnvironment(uvmEnvironmentButton,{request:fetch,snapshot,files,sourceId:uvmEnvironmentSource.id,jump:span=>{
      window.dispatchEvent(new CustomEvent('sael:source-jump',{
        detail:{artifact:span.sourceId,sourceContext:{snapshotId:snapshot.snapshotId,profileId:snapshot.profileId},
          span:{startLine:span.startLine,startColumn:span.startColumn,endLine:span.endLine,endColumn:span.endColumn},search:true}}))
    }})
  },error=>{$('notice').textContent=error.message})
}
let ensureCodeViewer=null
if(files.some(f=>f.artifactKind==='rtl')){
  const codeCoverageButton=document.createElement('button')
  codeCoverageButton.textContent='Code Coverage'
  diagnosticsButton.before(codeCoverageButton)
  bindLazyButton(codeCoverageButton,async()=>{
    const {setupCodeCoverage}=await import('../features/coverage/code-coverage.mjs')
    setupCodeCoverage(codeCoverageButton,{request:fetch,snapshot,profileId:snapshot.profileId,waivers:()=>byKind('Waiver'),jump:async target=>{
      try{const reveal=await ensureCodeViewer?.();if(!reveal?.(target))throw Error('RTL行を表示できません。')}
      catch(error){$('notice').textContent=error.message}
    }})
  },error=>{$('notice').textContent=error.message})
}
if(files.some(f=>['rtl','uvm','test','sva'].includes(f.artifactKind))){
  const codeViewerButton=document.createElement('button')
  codeViewerButton.textContent='Code Viewer'
  diagnosticsButton.before(codeViewerButton)
  ensureCodeViewer=createLazyFeature(async()=>{
    const {setupCodeViewer}=await import('../features/spec-rtl/code-viewer.mjs')
    return setupCodeViewer(codeViewerButton,{request:fetch,snapshot,files,profileId:snapshot.profileId})
  })
  bindLazyButton(codeViewerButton,ensureCodeViewer,error=>{$('notice').textContent=error.message})
}
{
  const formalVerificationButton=document.createElement('button')
  formalVerificationButton.textContent='Formal Verification'
  formalVerificationButton.id='formal-verification-open'
  diagnosticsButton.before(formalVerificationButton)
  bindLazyButton(formalVerificationButton,async()=>{
    const {setupFormalVerification}=await import('../features/verification-plan/formal-verification.mjs')
    setupFormalVerification(formalVerificationButton,{request:fetch,snapshot})
  },error=>{$('notice').textContent=error.message})
}
{
  const verificationWaiverButton=document.createElement('button')
  verificationWaiverButton.textContent='検証除外'
  diagnosticsButton.before(verificationWaiverButton)
  bindLazyButton(verificationWaiverButton,async()=>{
    const {setupVerificationWaivers}=await import('../features/verification-plan/verification-waiver.mjs')
    setupVerificationWaivers(verificationWaiverButton,{request:fetch,snapshot})
  },error=>{$('notice').textContent=error.message})
}
{
  const socEvaluationButton=document.createElement('button')
  socEvaluationButton.textContent='SoC評価'
  diagnosticsButton.before(socEvaluationButton)
  bindLazyButton(socEvaluationButton,async()=>{
    const {setupSocEvaluation}=await import('../features/contracts/soc-evaluation-fixture.mjs')
    setupSocEvaluation(socEvaluationButton,{request:fetch,snapshot,profileId:snapshot.profileId})
  },error=>{$('notice').textContent=error.message})
}
{
  const registerMapButton=document.createElement('button')
  registerMapButton.textContent='レジスタマップ'
  diagnosticsButton.before(registerMapButton)
  bindLazyButton(registerMapButton,async()=>{
    const {setupRegisterMap}=await import('../features/contracts/register-map.mjs')
    setupRegisterMap(registerMapButton,{request:fetch,snapshot,profileId:snapshot.profileId})
  },error=>{$('notice').textContent=error.message})
}
{
  const performanceButton=document.createElement('button')
  performanceButton.textContent='性能契約'
  diagnosticsButton.before(performanceButton)
  bindLazyButton(performanceButton,async()=>{
    const {setupPerformanceContract}=await import('../features/contracts/performance-contract.mjs')
    setupPerformanceContract(performanceButton,{request:fetch,snapshot,profileId:snapshot.profileId,jump:openAnalysisAnchor})
  },error=>{$('notice').textContent=error.message})
}
{
  const chipletButton=document.createElement('button')
  chipletButton.textContent='Chiplet契約'
  diagnosticsButton.before(chipletButton)
  const failureButton=document.createElement('button')
  failureButton.textContent='FAIL原因解析'
  failureButton.id='failure-analysis-open'
  diagnosticsButton.before(failureButton)
  const specReviewButton=document.createElement('button')
  specReviewButton.textContent='仕様レビュー'
  diagnosticsButton.before(specReviewButton)
  bindLazyButton(specReviewButton,async()=>{
    const {setupSpecReview}=await import('../features/spec-rtl/spec-review-workbench.mjs')
    setupSpecReview(specReviewButton,{request:fetch,snapshot,getRequirement:()=>current?.id,
      openRevision:async(id,anchor)=>{
        const file=db.get(anchor.artifact),s=anchor.span
        if(file?.artifactKind!=='spec'||!s)throw Error('改訂元の仕様原文を確認できません。')
        const {openManualRequirement}=await import('../features/gap-review/manual-requirement.mjs')
        await openManualRequirement(snapshot,file,`${s.startLine}:${s.startColumn}-${s.endLine}:${s.endColumn}`,db,{revisionId:id})
      }})
  },error=>{$('notice').textContent=error.message})
  const aiSpecReviewButton=document.createElement('button')
  aiSpecReviewButton.id='ai-spec-review-open'
  aiSpecReviewButton.textContent='AI仕様書レビュー'
  diagnosticsButton.before(aiSpecReviewButton)
  bindLazyButton(aiSpecReviewButton,async()=>{
    const {setupAiSpecReview}=await import('../features/ai-review/ai-spec-review.mjs')
    setupAiSpecReview(aiSpecReviewButton,{request:fetch,snapshot})
  },error=>{$('notice').textContent=error.message})
  const semanticButton=document.createElement('button')
  semanticButton.textContent='RTL 意味レビュー'
  semanticButton.id='rtl-semantic-review-open'
  diagnosticsButton.before(semanticButton)
  bindLazyButton(semanticButton,async()=>{
    const {setupSemanticReview}=await import('../features/spec-rtl/semantic-review.mjs')
    setupSemanticReview(semanticButton,{request:fetch,snapshot,getRequirement:()=>current?.id,catalog:searchArtifacts})
  },error=>{$('notice').textContent=error.message})
  bindLazyButton(failureButton,async()=>{
    const {setupFailureAnalysis}=await import('../features/contracts/failure-analysis.mjs')
    setupFailureAnalysis(failureButton,{request:fetch,snapshot,profileId:snapshot.profileId,waveFiles:files,
      resolveAnchor:async ref=>{
        let anchor=db.get(ref)
        if(!anchor&&snapshot.lazyAnchors&&/^[A-Z][A-Z0-9_-]*$/.test(ref)){
          const response=await fetch('/api/browse/'+snapshot.snapshotId+'/anchor/'+encodeURIComponent(ref),
            {headers:{'X-SAEL-Session':snapshot.session||''}})
          if(response.ok){anchor=await response.json();db.set(ref,anchor)}
        }
        if(anchor?.kind!=='Anchor'||!anchor.valid||!anchor.snapshot?.span)return null
        const file=filesById.get(anchor.artifact)
        return file?.hash?{artifact:anchor.artifact,hash:file.hash,span:anchor.snapshot.span}:null
      },
      openSource:(artifact,span)=>window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact,span,search:true}})),
      openWave:async (id,context)=>{
        const viewer=await ensureWaveform()
        if(!viewer?.openFailure(id,{...context,profileId:snapshot.profileId}))throw Error('登録されたVCDを開けません。')
      }})
  },error=>{$('notice').textContent=error.message})
  bindLazyButton(chipletButton,async()=>{
    const {setupChipletContract}=await import('../features/contracts/chiplet-contract.mjs')
    setupChipletContract(chipletButton,{request:(url,options={})=>fetch(url,{...options,
      headers:{...options.headers,'X-SAEL-Session':snapshot.session||''}}),snapshot,profileId:snapshot.profileId,jump:(anchorId)=>{
      const candidate=db.get(anchorId)
      const anchor=candidate?.kind==='Anchor'&&candidate.valid?candidate:null
      if(!anchor){$('notice').textContent='根拠anchorを解決できません: '+anchorId;return}
      window.dispatchEvent(new CustomEvent('sael:source-jump',{
        detail:{artifact:anchor.artifact,span:anchor.snapshot.span,search:true,relatedIds:[anchorId]}}))
    }})
  },error=>{$('notice').textContent=error.message})
}
const diagramPaths=new Map(files.filter(f=>f.artifactKind==='diagram').map(f=>[f.path,f]))
const artifactPaths=new Map()
for(const file of files){
  if(!['spec','rtl','test','uvm','sva','checker','coverage','log'].includes(file.artifactKind))continue
  if(file.artifactKind==='log'&&!/\.(log|txt|json|jsonl|csv|out)$/i.test(file.path))continue
  // Ambiguous paths must not silently open an arbitrary artifact.
  artifactPaths.set(file.path,artifactPaths.has(file.path)?null:file)
}
const defaultFile=createDefaultArtifactLookup(files,snapshot.profile?.orderedSources,{
  components:records.filter(r=>r.kind==='Component'),topModules:snapshot.profile?.topModules,profileId:snapshot.profileId
})
const head=document.querySelector('header')
head.querySelector('strong').textContent=snapshot.projectTitle||snapshot.projectId||'SAEL'
head.querySelector('strong').title=snapshot.projectId||''
head.querySelector('small').textContent=snapshot.profileId||''
head.querySelector('small').title=(snapshot.profile?.topModules||[]).join(', ')
const projectContext=head.querySelector('#project-context')
projectContext.querySelector('summary').textContent='版 '+(snapshot.snapshotId?.slice(0,10)||'未取得')
for(const [field,value] of Object.entries({
  project:snapshot.projectId,profile:snapshot.profileId,revision:snapshot.snapshotId,
  tops:(snapshot.profile?.topModules||[]).join(', ')
}))projectContext.querySelector('[data-context-'+field+']').textContent=value||'未指定'
head.querySelector('em').hidden=!snapshot.demo
document.title='SAEL · '+(snapshot.projectTitle||snapshot.projectId||'比較ビュー')
document.title='SAEL · '+head.querySelector('strong').textContent
const known=new Map()
const patternsByRequirement=new Map(),indexedPatternIds=new Set()
// Collect immutable snapshot kind lists while the catalog is hydrated.
// Repeated records.filter passes multiply startup work on large snapshots.
const snapshotKinds=new Map()
const snapshotKindLists=new Set(['Requirement','Anchor','Waiver'])
const db = await RecordStore.create(records,{signal:hydrationController.signal,onRecord:record=>{
  if(snapshotKindLists.has(record.kind)){
    if(!snapshotKinds.has(record.kind))snapshotKinds.set(record.kind,[])
    snapshotKinds.get(record.kind).push(record)
  }
  if(record.kind==='Requirement')known.set(record.id,record)
  indexPattern(record)
},onProgress:(done,total)=>{
  $('status').textContent='表示索引を準備中… '+done.toLocaleString()+' / '+total.toLocaleString()
}})
// A window is immutable for the snapshot lifetime. Admit traces once, even
// when two pages refer to the same child requirement or shared pattern.
const loaded=new Set()
const remoteImpacts=new Map()
const remoteImpactWeights=new Map()
let remoteImpactWeight=0
const remoteImpactBudget=16000
const remotePatterns=new Map()
function rememberPatternPage(id,page){
  remotePatterns.delete(id)
  remotePatterns.set(id,page)
  while(remotePatterns.size>8){
    const oldest=[...remotePatterns.keys()].find(key=>key!==current?.id&&key!==id)
    if(!oldest)break
    remotePatterns.delete(oldest)
    loaded.delete(oldest)
  }
}
const remoteRangeOwners=new WeakMap(), remoteRangePages=createDisplayWindowCache()
const verificationRanges=new Map()
const verificationRequests=new Map(),verificationFailures=new Set()
function rangeEndpoint(owner){
  return owner.startsWith('s:')?browse+'source-ranges/'+owner.slice(2):
    /^(v|va|vt|vta):/.test(owner)?
    browse+'verification-ranges/'+owner.slice(owner.indexOf(':')+1):
    browse+'impact-ranges/'+(/^(ia|ip):/.test(owner)?owner.slice(3):owner)
}
function rangeUrl(owner,params){
  if(owner.startsWith('v:'))params.set('kind','assertions')
  if(owner.startsWith('va:')){params.set('kind','assertions');params.set('approved','1')}
  if(owner.startsWith('vt:'))params.set('kind','tests')
  if(owner.startsWith('vta:')){params.set('kind','tests');params.set('approved','1')}
  if(owner.startsWith('ia:'))params.set('approved','1')
  if(owner.startsWith('ip:'))params.set('proposed','1')
  return rangeEndpoint(owner)+'?'+params
}
function verificationKey(id,kind){
  return kind==='tests'?'tests:'+id:id
}
function requestVerificationRanges(id,kind='assertions'){
  const key=verificationKey(id,kind)
  if(verificationRanges.has(key)||verificationRequests.has(key)||verificationFailures.has(key))return
  const controller=new AbortController()
  verificationRequests.set(key,controller)
  const signal=globalThis.AbortSignal?.any&&globalThis.AbortSignal?.timeout
    ?AbortSignal.any([controller.signal,AbortSignal.timeout(15000)]):controller.signal
  const relevant=()=>current?.id===id&&rightKind===(kind==='tests'?'test':'sva')
  fetch(browse+'verification/'+id+'?kind='+kind,{signal}).then(response=>{
    if(!response.ok)throw Error('検証対応範囲を取得できません。')
    return response.json()
  }).then(data=>{
    if(controller.signal.aborted)return
    remoteRangeOwners.set(data.active,(kind==='tests'?'vt:':'v:')+id)
    remoteRangeOwners.set(data.followActive,(kind==='tests'?'vta:':'va:')+id)
    // The active list has a representative for every linked artifact.
    // Missing catalog metadata must never hide a potentially valid step.
    const available=new Set()
    for(const anchor of data.active){
      const type=db.get(anchor.artifact)?.artifactKind
      if(!type){available.clear();break}
      available.add(type)
    }
    if(available.size||data.activeCount===0)data.stepKinds=available
    verificationRanges.set(key,data)
    while(verificationRanges.size>4)verificationRanges.delete(verificationRanges.keys().next().value)
    if(relevant())scheduleRender()
  }).catch(()=>{
    if(controller.signal.aborted)return
    verificationFailures.add(key)
    if(relevant())scheduleRender()
  }).finally(()=>{if(verificationRequests.get(key)===controller)verificationRequests.delete(key)})
}
function showVerificationRequest(pane,id,kind){
  const key=verificationKey(id,kind)
  const failed=verificationFailures.has(key)
  const status=document.createElement('p')
  status.setAttribute('role','status')
  status.textContent=failed?'検証対応範囲を取得できませんでした。':'検証対応範囲を取得中…'
  pane.replaceChildren(status)
  if(!failed)return
  const retry=document.createElement('button')
  retry.textContent='再取得'
  retry.onclick=()=>{
    verificationFailures.delete(key)
    scheduleRender()
  }
  pane.append(retry)
}
const browse='/api/browse/'+snapshot.snapshotId+'/'
const openReverseDetails=setupReverseSelectionDetails({
  request:(owner,range,start,signal)=>fetchSelectionResult('reverse-selection/'+encodeURIComponent(owner),
    new URLSearchParams({...range,start:String(start),size:'20'}),signal),
  openRequirement:id=>{const target=db.get(id)||known.get(id);if(target)chooseLinkedRequirement(target);else openCatalogItem(id)}
})
const reverseTargetButton=document.createElement('button')
reverseTargetButton.textContent='成果物逆引き'
$('navigator-toggle').after(reverseTargetButton)
setupReverseTarget({button:reverseTargetButton,currentTarget:()=>mounted.get('rtl')?.art||mounted.get('spec')?.art,
  request:async(target,start,signal)=>{
    const response=await fetch(browse+'reverse-target/'+encodeURIComponent(target)+'?start='+start+'&size=20',{signal})
    if(!response.ok)throw Error('関連要求を取得できません。IDと対象版を確認してください。')
    return response.json()
  },openRequirement:id=>openCatalogItem(id)})
const forwardTargetButton=document.createElement('button')
forwardTargetButton.textContent='要求の関連成果物'
reverseTargetButton.before(forwardTargetButton)
setupForwardTarget({button:forwardTargetButton,currentRequirement:()=>current.id,
  request:async(id,start,signal)=>{
    const response=await fetch(browse+'forward-target/'+id+'?start='+start+'&size=20',{signal})
    if(!response.ok)throw Error('要求の関連成果物を取得できません。')
    return response.json()
  },openTarget:(row,id)=>{
    if(row.anchor&&row.span)window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{
      artifact:row.target,span:row.span,hash:row.contentHash,search:true,relatedIds:[id]}}))
    else openCatalogItem(row.target)
  }})
const traceDock=setupTraceDock({
  getRelated:owner=>selectionContext.value().related.filter(item=>item.kind==='Trace'&&item.scope?.ownerId===owner).map(item=>item.id),
  onRelated:(owner,ids)=>{
    const scope={ownerId:owner,projectId:snapshot.projectId,profileId:snapshot.profileId,snapshotId:snapshot.snapshotId}
    publishSelectionContext(selectionContext.setRelated(ids.map(id=>({kind:'Trace',id,scope,revisionId:snapshot.snapshotId}))))
    scheduleRender(null)
  },
  loadSources:async(id,start,signal)=>{
    const response=await fetch(browse+'trace-dock-sources/'+id+'?'+new URLSearchParams({start:String(start)}),{signal})
    if(!response.ok)throw Error('仕様範囲を取得できません。')
    return response.json()
  },
  loadPage:async(id,start,state,signal,q,role)=>{
    const query=new URLSearchParams({start:String(start),state,q,role})
    const response=await fetch(browse+'trace-dock/'+id+'?'+query,{signal})
    if(!response.ok)throw Error('関連付けページを取得できません。')
    return response.json()
  },
  loadEvidence:async(pattern,checkpoint,signal)=>{
    const query=new URLSearchParams({checkpoint,start:'0',size:'1'})
    const response=await fetch(browse+'checkpoint-evidence/'+pattern+'?'+query,{signal})
    if(!response.ok)throw Error('実行証跡を取得できません。')
    const data=await response.json()
    return evidenceStates[data.state]||'状態不明'
  },
  jump:(anchor,owner)=>window.dispatchEvent(new CustomEvent('sael:source-jump',{
    detail:{artifact:anchor.artifact,span:anchor.snapshot.span,search:true,relatedIds:[owner.id]}})),
  review:id=>document.dispatchEvent(new CustomEvent('sael:review-trace',{detail:id})),
  openOwner:id=>openCatalogItem(id)
})
const graphPanel=$('trace-graph'), graphToggle=document.querySelector('[data-trace-graph-toggle]')
const graphSources=new Map(), graphKinds=new Map(), graphViews=new Map()
let graphOwner=null, graphScope=null
const graphSourceCursors=new Map()
const currentGraphScope=()=>JSON.stringify([snapshot.projectId,snapshot.snapshotId,snapshot.profileId])
const graphSource=(anchor,label)=>({id:anchor.id,label,anchor})
async function graphPage(ref,mode,cursor=null){
  const scope=currentGraphScope(),snapshotId=snapshot.snapshotId,profileId=snapshot.profileId
  const {indexedTracePage}=await import('../features/trace-graph/trace-neighbors.mjs')
  const page=await indexedTracePage({ref,mode,cursor,snapshotId,profileId,get:async path=>{
    const response=await fetch('/api/v1/'+path,{headers:{'X-SAEL-Session':snapshot.session||''}})
    if(!response.ok)throw Error('近傍を取得できません。')
    return response.json()
  }})
  if(scope!==currentGraphScope())throw Error('版が変わりました。')
  return page
}
async function graphSourcePage(ref,append=false){
  const id=typeof ref==='string'?ref:ref.id,key=id+(ref?.fieldId?'#'+ref.fieldId:'')
  const cursor=append?graphSourceCursors.get(key):null
  if(append&&!cursor)return
  const page=await graphPage(ref,'sources',cursor), list=append?[...(graphSources.get(key)||[])]:[]
  for(const source of page.sources||[]){
    const anchor=source.anchor
    if(anchor?.valid&&anchor.snapshot?.span&&!list.some(item=>item.id===anchor.id))
      list.push(graphSource(anchor,anchor.id+' · L'+anchor.snapshot.span.startLine))
  }
  graphSources.set(key,list)
  if(page.nextCursor)graphSourceCursors.set(key,page.nextCursor);else graphSourceCursors.delete(key)
}
const graphHost={
  sourcesFor:ref=>graphSources.get(ref.id+(ref.fieldId?'#'+ref.fieldId:''))||[],
  hasMoreSources:ref=>graphSourceCursors.has(ref.id+(ref.fieldId?'#'+ref.fieldId:'')),
  moreSources:ref=>graphSourcePage(ref,true),
  openSource:({anchor})=>window.dispatchEvent(new CustomEvent('sael:source-jump',{
    detail:{artifact:anchor.artifact,span:anchor.snapshot.span,search:true,relatedIds:[graphOwner]}})),
  openReviewDrawer:edge=>document.dispatchEvent(new CustomEvent('sael:review-trace',{detail:edge.reviewTraceId||edge.traceId})),
  neighbors:async (ref,{cursor=null}={})=>{
    const page=await graphPage(ref,'edges',cursor)
    if(!cursor)await graphSourcePage(ref)
    return {...page,partial:page.partial||page.remaining>0}

  }
}
async function graphSync(requirement){
  if(!requirement||graphPanel.hidden)return
  const scope=currentGraphScope(), snapshotId=snapshot.snapshotId, profileId=snapshot.profileId
  if(graphScope!==scope){
    for(const entry of graphViews.values())entry.root.remove()
    graphViews.clear();graphSources.clear();graphKinds.clear();graphSourceCursors.clear()
    graphScope=scope
  }
  graphOwner=requirement.id
  for(const [id,entry] of graphViews)entry.root.hidden=id!==requirement.id
  if(graphViews.has(requirement.id))return
  const root=document.createElement('div')
  graphPanel.append(root)
  const entry={root,view:null}
  graphViews.set(requirement.id,entry)
  const live=()=>currentGraphScope()===scope&&graphViews.get(requirement.id)===entry
  graphKinds.set(requirement.id,'requirement')
  try{
    await graphSourcePage(requirement.id)
    const {mountTraceGraphView}=await import('../features/trace-graph/trace-graph-view.mjs')
    if(!live())return
    entry.view=mountTraceGraphView({root,snapshotId,profileId,
      nodes:[{entityRef:{id:requirement.id},kind:'requirement',label:requirement.id+(requirement.title?' '+requirement.title:'')}],
      host:graphHost,current:()=>({snapshotId:snapshot.snapshotId,profileId:snapshot.profileId})})
    root.hidden=graphOwner!==requirement.id
  }catch(error){
    if(live()){root.remove();graphViews.delete(requirement.id)}
    throw error
  }
}
graphToggle.onclick=()=>{
  graphPanel.hidden=!graphPanel.hidden
  graphToggle.setAttribute('aria-expanded',String(!graphPanel.hidden))
  graphToggle.textContent=graphPanel.hidden?'関係グラフを開く':'関係グラフを閉じる'
  graphSync(current).catch(error=>{$('notice').textContent='関係グラフを読み込めませんでした。';console.error(error)})
}
window.addEventListener('popstate',()=>{
  const entry=graphViews.get(graphOwner)
  if(entry?.view?.savedCount()>0)entry.view.back()
})
const deferredPatterns=new Map(), fieldPageCache=new Map(), fieldPending=new Map(), fieldLoaded=new Map()
const fieldQueue=[]
let fieldWorkers=0
function queueField(work){
  return new Promise((resolve,reject)=>{
    fieldQueue.push({work,resolve,reject})
    drainFields()
  })
}
function drainFields(){
  while(fieldWorkers<4&&fieldQueue.length){
    const job=fieldQueue.shift()
    fieldWorkers++
    Promise.resolve().then(job.work).then(job.resolve,job.reject).finally(()=>{
      fieldWorkers--
      drainFields()
    })
  }
}
let listRevision=0, renderedListRevision=-1
let graphRevision=0
const impactCache=new Map()
let impactCacheWeight=0
const impactCacheBudget=16000
// Retain at most one result larger than the ordinary LRU budget.
let largeImpactEntry=null
const children=new Map(), parents=new Map()
const intervalIndexThreshold=24
const patternCache=new Map()
const patternCacheLimit=256
let patternCacheWeight=0
const patternCacheBudget=16000
const svaCache=new Map()
const candidateCheckCache=new Map()
let svaCacheWeight=0
const svaCacheBudget=16000
let largeApprovedChecks=null
// Reverse index the direct requirement references once. Rendering a new
// requirement then reads only its own patterns instead of scanning every
// loaded record on each pane change.
function indexPattern(item){
  if(item?.kind!=='VerificationPattern'||indexedPatternIds.has(item.id))return false
  indexedPatternIds.add(item.id)
  for(const requirement of item.requirements||[])append(patternsByRequirement,requirement,item)
  return true
}
let rightKind='rtl'
let navigation=0, pendingWindow=null, hitRequest=0, hitController=null, restoreAccessController=null, relationMapSelection=null
const quickIntents=createNavigationIntents()
const selectionLookup=createSelectionLookup()
let hitAnchors=[], hitAnchorTotal=0, hitLine=0, hitArtifact='', hitAnchorPage=null,
  hitAnchorOffset=0, hitOwnerOffset=0, hitLocalOwners=null, hitFromSearch=false, hitRange=null
const hitAnchorPageSize=64, hitOwnerPageSize=100
function append(map,key,value){
  if(!map.has(key))map.set(key,[])
  map.get(key).push(value)
}
function appendUnique(map,key,value){
  let values=map.get(key)
  if(!values){values=[];map.set(key,values)}
  if(!values.includes(value))values.push(value)
}
function appendIncoming(key,owner){
  let owners=incoming.get(key)
  if(!owners){owners=new Set();incoming.set(key,owners)}
  owners.add(owner)
}
function appendObserved(item){
  let fields=observedByCheckpoint.get(item.from.id)
  if(!fields){fields=new Map();observedByCheckpoint.set(item.from.id,fields)}
  for(const ref of item.anchors)append(fields,item.from.fieldId||'',ref.anchorId)
  if(item.reviewState==='approved'){
    let approved=approvedVerificationByCheckpoint.get(item.from.id)
    if(!approved){approved=new Map();approvedVerificationByCheckpoint.set(item.from.id,approved)}
    for(const ref of item.anchors)append(approved,item.from.fieldId||'',ref.anchorId)
  }
}
const windowReads=createSharedReads(32,64,120000)
window.addEventListener('sael:permission-revoked',()=>windowReads.clear())
function fetchWindow(id,signal){
  return windowReads.run(id,sharedSignal=>loadWindow(id,sharedSignal),signal)
}
async function loadWindow(id,signal){
  const started=renderMetrics?performance.now():0
  let data=null
  if(startupWindow?.id===id){
    const pending=startupWindow
    startupWindow=null
    data=await pending.promise
  }
  if(!data){
    const res=await fetch(browse+'window/'+id+'?compact=1',{signal})
    if(!res.ok)throw Error('snapshot')
    data=await res.json()
  }
  if(signal?.aborted)return
  if(data.patternPage)rememberPatternPage(id,data.patternPage)
  if(data.impact){
    const {id,value}=data.impact
    value.remoteId=id
    remoteRangeOwners.set(value.active,id)
    value.followRanges=value.followAnchor?[value.followAnchor]:[]
    remoteRangeOwners.set(value.followRanges,'ia:'+id)
    value.previewRanges=value.previewAnchor?[value.previewAnchor]:[]
    remoteRangeOwners.set(value.previewRanges,'ip:'+id)
    remoteImpactWeight-=remoteImpactWeights.get(id)||0
    const weight=Math.max(1,(value.active?.length||0)+(value.components?.length||0)+
      (value.targets||[]).reduce((n,target)=>n+1+(target.refs?.length||0),0))
    remoteImpactWeights.set(id,weight)
    remoteImpactWeight+=weight
    remoteImpacts.delete(id)
    remoteImpacts.set(id,value)
    while(remoteImpacts.size>32||remoteImpactWeight>remoteImpactBudget){
      const oldest=[...remoteImpacts.keys()].find(key=>key!==id&&key!==current?.id&&key!==pinned?.id)
      if(!oldest)break
      remoteImpactWeight-=remoteImpactWeights.get(oldest)||0
      remoteImpactWeights.delete(oldest)
      remoteImpacts.delete(oldest)
      loaded.delete(oldest)
    }
  }
  hydrateWindow(data)
  if(renderMetrics)window.dispatchEvent(new CustomEvent('sael:render-phase',{
    detail:{phase:'window',ms:performance.now()-started}}))
}
function hydrateWindow(data){
  let listChanged=false, graphChanged=false
  if(data.deferredVerified)Object.assign(snapshot.deferredVerified||=(Object.create(null)),data.deferredVerified)
  if(data.deferredPatternOwners)Object.assign(snapshot.deferredPatternOwners||=(Object.create(null)),data.deferredPatternOwners)
  const affectedOwners=new Set(), allocationOwners=new Set()
  for(const [id,fields] of Object.entries(data.deferredPatterns||{})){
    deferredPatterns.set(id,new Map(fields.map(field=>[field.kind+'/'+field.field,field])))
    for(const field of fields)for(const anchor of [
      ...Object.values(field.approvedFirst||{}),...Object.values(field.candidateFirst||{})])
      if(!db.has(anchor.id))db.set(anchor.id,anchor)
  }
  for(const item of data.records){
    if(item.kind==='Requirement'){
      const catalog=known.get(item.id)
      if(catalog&&!Object.hasOwn(catalog,'sourceAnchors')){
        Object.assign(catalog,item)
        listChanged=true
      }else known.set(item.id,item)
      db.set(item.id,item)
      if(item.parent){parents.set(item.id,item.parent);appendUnique(children,item.parent,item.id)}
    }
    if(item.kind==='Trace'){
      if(!db.has(item.id)){
        append(snapshot.grouped,item.from.id,item)
        if(!['rejected','stale','invalid'].includes(item.reviewState)){
          if(item.relation==='observed_by')appendObserved(item)
          else append(outgoing,item.from.id+'/'+item.relation,item)
          if(item.relation==='realized_by'&&item.reviewState==='approved'){
            let fields=approvedVerificationByCheckpoint.get(item.from.id)
            if(!fields){fields=new Map();approvedVerificationByCheckpoint.set(item.from.id,fields)}
            for(const ref of item.anchors)append(fields,item.from.fieldId||'',ref.anchorId)
          }
        }
        else if(item.reviewState==='stale'&&item.relation==='implemented_by')
          append(outgoing,item.from.id+'/'+item.relation,item)
        if(!['rejected','stale','invalid'].includes(item.reviewState))
          for(const ref of item.anchors)appendIncoming(ref.anchorId,item.from.id)
        affectedOwners.add(item.from.id)
        if(item.relation==='allocated_to')allocationOwners.add(item.from.id)
        graphChanged=true
      }
    }
    if(item.kind==='VerificationPattern'&&indexPattern(item)){
      for(const owner of item.requirements||[])affectedOwners.add(owner)
      graphChanged=true
    }
    db.set(item.id,item)
  }
  if(listChanged)listRevision++
  if(graphChanged){
    graphRevision++
    // Expand shared ancestors once, even when a window contains thousands
    // of siblings or a deep chain. Set iteration also visits newly added IDs.
    for(const owner of affectedOwners){
      const parent=parents.get(owner)
      if(parent)affectedOwners.add(parent)
    }
    // Allocation is inherited by descendants as well as summarized by
    // ancestors. Only cached descendants can need invalidation.
    const descendants=[...allocationOwners], seen=new Set(descendants)
    for(const owner of descendants)for(const child of children.get(owner)||[]){
      if(!seen.has(child)){seen.add(child);descendants.push(child);affectedOwners.add(child)}
    }
    patternCacheWeight=0
    for(const [key,entry] of patternCache){
      if(affectedOwners.has(key))patternCache.delete(key)
      else patternCacheWeight+=entry.weight
    }
    svaCache.clear();svaCacheWeight=0;candidateCheckCache.clear()
    impactCacheWeight=0
    for(const [key,entry] of impactCache){
      if(affectedOwners.has(key))impactCache.delete(key)
      else impactCacheWeight+=entry.weight
    }
    if(largeImpactEntry&&affectedOwners.has(largeImpactEntry.id))largeImpactEntry=null
  }
  for(const [key,ids] of Object.entries(data.incoming||{})){
    for(const owner of ids)appendIncoming(key,owner)
  }
  for(const owner of data.loaded||[])loaded.add(owner)
}
// All pattern panes publish into one shared page for the selected requirement.
let patternPageRequest=null
async function fetchPatternPage(id,query,signal,allowInactive=false){
  if(signal?.aborted||(!allowInactive&&current.id!==id))return false
  patternPageRequest?.abort()
  const controller=patternPageRequest=new AbortController(), intent=navigation
  const cancel=()=>controller.abort()
  const active=()=>patternPageRequest===controller&&!controller.signal.aborted&&
    (allowInactive||current.id===id)&&navigation===intent
  signal?.addEventListener('abort',cancel,{once:true})
  try{
    const response=await fetch(browse+'pattern-page/'+id+'?'+new URLSearchParams({...query,compact:'1'}),
      {signal:controller.signal})
    if(!active())return false
    if(!response.ok)throw Error('検証パタンを取得できません。')
    const data=await response.json()
    if(!active())return false
    hydrateWindow(data)
    rememberPatternPage(id,{ids:data.ids,total:data.total,offset:data.offset})
    const cached=patternCache.get(id)
    if(cached){patternCacheWeight-=cached.weight;patternCache.delete(id)}
    return true
  }catch(error){
    if(!active())return false
    throw error
  }finally{
    signal?.removeEventListener('abort',cancel)
    if(patternPageRequest===controller)patternPageRequest=null
  }
}
function cancelNavigation(keepIntent=null){
  // Pagination belongs to one view intent, including A → B → A.
  quickIntents.cancel(keepIntent)
  patternPageRequest?.abort()
  linkRequest?.abort()
  linkRequest=null
  cancelEvidencePatternPage()
  hitRequest++
  hitController?.abort()
  hitController=null
  selectionLookup.cancel()
  sourcePrefetch.cancel()
  relatedNavigation?.abort()
  restoreAccessController?.abort()
  restoreAccessController=null
  relationMapSelection?.abort()
  relationMapSelection=null
  navigation++
  pendingWindow?.abort()
  pendingWindow=null
  restoring=false
  restoreView=null
  if(!restoringReloadPositions)historySourcePositions.clear()
  $('review-open').disabled=false
}
function failedWindow(){
  $('notice').textContent='関連情報を取得できません。最新版を読み込んでください。'
  $('fresh').hidden=false
}
async function fetchSelectionResult(action,query,signal,onWait=()=>{}){
  // Bound the entire request, including stalled headers and response bodies.
  signal=AbortSignal.any([signal,AbortSignal.timeout(120000)])
  const deadline=performance.now()+120000
  while(true){
    const response=await fetch(browse+action+'?'+query,{signal})
    if(signal.aborted)throw signal.reason
    if(response.status!==202&&response.status!==429){
      if(!response.ok)throw Error('関連範囲を取得できません。')
      return response.json()
    }
    if(performance.now()>deadline)throw Error('範囲索引の準備がタイムアウトしました。再試行してください。')
    onWait(response.status)
    await new Promise((resolve,reject)=>{
      const abort=()=>{clearTimeout(timer);reject(signal.reason)}
      const timer=setTimeout(()=>{signal.removeEventListener('abort',abort);resolve()},350)
      if(signal.aborted)abort()
      else signal.addEventListener('abort',abort,{once:true})
    })
  }
}
function hitDetailButton(id){
  if(!hitArtifact||!/^[A-Z][A-Z0-9_-]*$/.test(id))return ''
  return '<button type="button" data-hit-owner-detail="'+id+'" aria-label="'+id+' の関連根拠">根拠</button>'
}
async function showHitPage(allowAuto=true){
  hitController?.abort()
  const controller=new AbortController()
  hitController=controller
  const ticket=++hitRequest
  if(snapshot.windowed){
    const query=new URLSearchParams({artifact:hitArtifact,first:String(hitLine),
      column:String(hitRange?.column||1),last:String(hitRange?(hitRange.lastLine||hitLine):hitLine+1),
      endColumn:String(hitRange?.endColumn||1),start:String(hitOwnerOffset),size:String(hitOwnerPageSize)})
    try{
      const result=await fetchSelectionResult('reverse-selection',query,controller.signal)
      if(ticket!==hitRequest||controller.signal.aborted)return
      if(hitController===controller)hitController=null
      if(allowAuto&&result.total===1&&result.autoEligible&&hitOwnerOffset===0){
        const target=db.get(result.items[0])||known.get(result.items[0])
        if(target)return chooseLinkedRequirement(target)
      }
      const buttons=result.items.map(id=>db.get(id)||known.get(id)).filter(Boolean)
        .map(item=>button(item.id,short(item))+hitDetailButton(item.id)).join('')
      const nav=result.total>hitOwnerPageSize?'<button data-hit-owner-step="-1" '+(hitOwnerOffset===0?'disabled':'')+
        '>前の要求</button><small>要求 '+(hitOwnerOffset+1)+'–'+Math.min(hitOwnerOffset+hitOwnerPageSize,result.total)+' / '+result.total+
        '</small><button data-hit-owner-step="1" '+(hitOwnerOffset+hitOwnerPageSize>=result.total?'disabled':'')+'>次の要求</button>':''
      const caution=result.total===1&&!result.autoEligible?' · 未承認または間接の関連 · 選択して確認':''
      $('status').innerHTML=(result.total?'関連要求 '+result.total+' 件':'関連要求なし')+caution+buttons+nav
    }catch(error){if(ticket===hitRequest&&error.name!=='AbortError')failedWindow()}
    return
  }
  hitLocalOwners??=reverse(hitAnchors)
  const total=hitLocalOwners.length
  const owners=hitLocalOwners.slice(hitOwnerOffset,hitOwnerOffset+hitOwnerPageSize).map(owner=>owner.id)
  if(hitController===controller)hitController=null
  const only=total===1?hitLocalOwners[0]:null
  const selectedAnchors=only?new Set(hitAnchors):null
  const autoEligible=only&&((only.sourceAnchors||[]).some(id=>selectedAnchors.has(id))||
    (snapshot.grouped.get(only.id)||[]).some(t=>t.reviewState==='approved'&&
      t.anchors.some(ref=>selectedAnchors.has(ref.anchorId))))
  if(allowAuto&&total===1&&autoEligible&&hitOwnerOffset===0){
    const target=db.get(owners[0])||known.get(owners[0])
    if(target)return chooseLinkedRequirement(target)
  }
  const buttons=owners.map(id=>db.get(id)||known.get(id)).filter(Boolean)
    .map(item=>button(item.id,short(item))+hitDetailButton(item.id)).join('')
  const ownerNav=total>hitOwnerPageSize?'<button data-hit-owner-step="-1" '+(hitOwnerOffset===0?'disabled':'')+
    '>前の要求</button><small>要求 '+(hitOwnerOffset+1)+'–'+Math.min(hitOwnerOffset+hitOwnerPageSize,total)+' / '+total+
    '</small><button data-hit-owner-step="1" '+(hitOwnerOffset+hitOwnerPageSize>=total?'disabled':'')+'>次の要求</button>':''
  const caution=total===1&&!autoEligible?' · 未承認または間接の関連 · 選択して確認':''
  $('status').innerHTML=(total?'関連要求 '+total+' 件':'関連要求なし')+caution+buttons+ownerNav
}

// An explicit source-to-requirement jump opens the comparison on narrow
// screens, where the specification and comparison cannot both be visible.
function chooseLinkedRequirement(target){
  const fromSpec=db.get(hitArtifact)?.artifactKind==='spec'
  const fromSearch=hitFromSearch
  // A unique reverse match navigates automatically. Keep the source viewport
  // just as when the user chooses an owner from the result list.
  if(fromSpec&&hitArtifact===mounted.get('spec')?.art)preserveSpecScroll=true
  if(fromSearch||(hitArtifact&&hitArtifact===mounted.get('rtl')?.art))preserveRTLScroll=true
  hitFromSearch=false
  choose(target)
  if(fromSearch&&matchMedia('(max-width: 900px)').matches)setMobilePane('spec')
  if(fromSpec&&matchMedia('(max-width: 900px)').matches)setMobilePane('right')
}
// The published snapshot array is immutable. Reuse each kind's lookup across
// pane updates instead of rescanning the entire catalog on every selection.
const byKind = k => {
  return (snapshotKinds.get(k)||[]).slice()
}
const reqs = byKind('Requirement')
if(!snapshot.windowed)reqs.sort((a,b)=>a.id.localeCompare(b.id))
for(const r of reqs)if(r.parent){if(!children.has(r.parent))children.set(r.parent,[]);children.get(r.parent).push(r.id);parents.set(r.id,r.parent)}
const anchors = byKind('Anchor').filter(a=>a.valid)
if(snapshot.invalidAnchors||anchors.length!==byKind('Anchor').length)
  $('notice').textContent='版または範囲が一致しません。該当箇所のジャンプを停止しました。'
function reverse(ids){
  const found=new Set()
  for(const id of ids){
    for(const owner of db.sourceOwnersFor(id))found.add(owner)
    for(const key of incoming.get(id)||[]){
      const item=db.get(key)
      if(item?.kind==='Requirement')found.add(item)
      if(item?.kind==='VerificationPattern')
        for(const req of incoming.get(key)||[])if(db.has(req))found.add(db.get(req))
    }
  }
  return [...found]
}
const links=(id,rel)=>outgoing.get(id+'/'+rel)||[]
const emptyRanges=Object.freeze([]), specRanges=new WeakMap()
const resolveLargeSpec=createAnchorResolver({lookup:id=>db.get(id),revision:()=>db.anchorVersion,
  onReady:()=>{preserveSpecScroll=true;render()}})
const remoteSpecRanges=new WeakMap()
let selectedSpecFile=null
const spec = r=>{
  if(r.deferredSourceCount){
    let ranges=remoteSpecRanges.get(r)
    if(!ranges){
      ranges=r.sourcePreview?.valid?[r.sourcePreview]:[]
      remoteSpecRanges.set(r,ranges)
      remoteRangeOwners.set(ranges,'s:'+r.id)
    }
    return ranges
  }
  const ids=r.sourceAnchors
  if(!ids)return r.sourcePreview?.valid?[r.sourcePreview]:emptyRanges
  if(ids.length>5000&&r===current){
    const result=resolveLargeSpec(ids,()=>current?.sourceAnchors===ids)
    $('spec-anchor-status').hidden=!result.pending
    return result.ranges
  }
  let ranges=specRanges.get(ids)
  if(!ranges){
    ranges=ids.map(id=>db.get(id)).filter(a=>a?.valid)
    // Windowed catalogs may arrive before their anchor records. Do not
    // permanently cache an incomplete list while hydration is in progress.
    if(ranges.length===ids.length)specRanges.set(ids,ranges)
    if(!ranges.length&&r.sourcePreview?.valid)return [r.sourcePreview]
  }
  return ranges
}
function implementation(r){
  const remote=remoteImpacts.get(r.id)
  if(remote){remoteImpacts.delete(r.id);remoteImpacts.set(r.id,remote);return remote}
  if(largeImpactEntry?.id===r.id)return largeImpactEntry.value
  const cached=impactCache.get(r.id)
  if(cached){impactCache.delete(r.id);impactCache.set(r.id,cached);return cached.value}
  // Keep the link-bar preview bounded and preserve drawable references for
  // the independent trace index.
  const visited=new Set([r.id]),queue=[r.id],groups=new Map()
  let cursor=0,direct=0,indirect=0
  const rtlLinkStates={approved:0,candidate:0,stale:0,unresolved:0,inactive:0}
  let followAnchor=null,followKey=null,previewAnchor=null,previewKey=null
  const components=new Map()
  const inheritedOwners=new Map()
  while(cursor<queue.length){
    const owner=queue[cursor++]
    for(const child of children.get(owner)||[])if(!visited.has(child)){visited.add(child);queue.push(child)}
    for(const trace of links(owner,'allocated_to')){
      const component=db.get(trace.to.id)
      if(component?.kind!=='Component')continue
      let item=components.get(component.id)
      if(!item){item={component,allApproved:true,direct:0,indirect:0,inherited:0,inheritedFrom:[]};components.set(component.id,item)}
      item.allApproved&&=trace.reviewState==='approved'
      if(owner===r.id)item.direct++;else item.indirect++
    }
    for(const t of links(owner,'implemented_by')){
      for(const ref of t.anchors.length?t.anchors:[null]){
        const anchor=ref&&db.get(ref.anchorId)
        if(db.get(anchor?.artifact)?.artifactKind!=='rtl'&&db.get(t.to?.id)?.artifactKind!=='rtl')continue
        const state=t.reviewState==='stale'?'stale':t.reviewState==='rejected'?'inactive':!anchor?.valid?'unresolved':
          t.reviewState==='approved'?'approved':t.reviewState==='proposed'?'candidate':'inactive'
        rtlLinkStates[state]++
      }
      if(t.reviewState!=='stale'){if(owner===r.id)direct++;else indirect++}
      const node=db.get(t.from.id)||{id:t.from.id,title:t.from.id}
      for(const ref of t.anchors){
        const anchor=db.get(ref.anchorId)
        if(['approved','proposed'].includes(t.reviewState)&&anchor?.valid&&db.get(anchor.artifact)?.artifactKind==='rtl'){
          const span=anchor.snapshot.span
          const key=[Number(owner!==r.id),db.get(anchor.artifact)?.path||'',span.startLine,span.startColumn,anchor.id]
          const previous=t.reviewState==='approved'?followKey:previewKey
          if(preferRtlEndpoint(owner,r.id,t.reviewState,key,previous)){
            if(t.reviewState==='approved'){followKey=key;followAnchor=anchor}
            else{previewKey=key;previewAnchor=anchor}
          }
        }
        let group=groups.get(ref.anchorId)
        if(!group){group={anchor:db.get(ref.anchorId),refs:[],renderRefs:[],staleRefs:[],count:0,allApproved:true,anyApproved:false,anyProposed:false,anyDirect:false,anyIndirect:false,anyActive:false,anyStale:false};groups.set(ref.anchorId,group)}
        group.count++
        group.allApproved&&=t.reviewState==='approved'
        group.anyApproved||=t.reviewState==='approved'
        group.anyProposed||=t.reviewState==='proposed'
        group.anyStale||=t.reviewState==='stale'
        group.anyActive||=t.reviewState==='approved'||t.reviewState==='proposed'
        group.anyDirect||=owner===r.id
        group.anyIndirect||=owner!==r.id
        const entry={ref,t,node}
        if(group.refs.length<20)group.refs.push(entry)
        if(t.reviewState==='approved'||t.reviewState==='proposed')group.renderRefs.push(entry)
        else if(t.reviewState==='stale'&&owner===r.id)group.staleRefs.push(entry)
      }
    }
  }
  for(const ancestor of ancestors(r.id,parents)){
    for(const trace of links(ancestor,'allocated_to')){
      const component=db.get(trace.to.id)
      if(component?.kind!=='Component')continue
      let item=components.get(component.id)
      if(!item){item={component,allApproved:true,direct:0,indirect:0,inherited:0,inheritedFrom:[]};components.set(component.id,item)}
      item.allApproved&&=trace.reviewState==='approved'
      item.inherited++
      let owners=inheritedOwners.get(component.id)
      if(!owners){owners=new Set();inheritedOwners.set(component.id,owners)}
      if(!owners.has(ancestor)){owners.add(ancestor);item.inheritedFrom.push(ancestor)}
    }
  }
  const targets=[],followRanges=[],active=[]
  const previewRanges=previewAnchor?.valid?[previewAnchor]:[]
  // Preserve insertion order for link-bar pagination. Reuse the grouping
  // table for ID lookup and keep compact sorted offsets for sparse RTL links.
  const large=groups.size>256
  const rtlOffsets=large?new Uint32Array(groups.size):null
  const proposedOffsets=large&&!followAnchor?new Uint32Array(groups.size):null
  let rtlCount=0,proposedCount=0,weight=components.size
  for(const [id,target] of groups){
    const index=targets.length,anchor=target.anchor
    targets.push(target)
    if(large)groups.set(id,index)
    weight+=1+target.refs.length+target.renderRefs.length+target.staleRefs.length
    if(!anchor?.valid)continue
    // Groups are keyed by anchor ID. Collect the preview while finalizing
    // targets so large snapshots do not require another full traversal.
    if(target.anyProposed&&anchor.artifact===previewAnchor?.artifact&&anchor.id!==previewAnchor?.id)
      previewRanges.push(anchor)
    if(target.anyApproved)followRanges.push(anchor)
    if(!target.anyActive)continue
    active.push(anchor)
    if(large&&db.get(anchor.artifact)?.artifactKind==='rtl'){
      rtlOffsets[rtlCount++]=index
      if(proposedOffsets&&target.anyProposed)proposedOffsets[proposedCount++]=index
    }
  }
  const value={direct,indirect,targets,followAnchor,previewAnchor,followRanges,active,rtlLinkStates,
               previewRanges,
               components:[...components.values()]}
  if(large){
    value.positions=groups
    value.rtlOffsets=rtlOffsets.subarray(0,rtlCount)
    if(proposedOffsets)value.proposedOffsets=proposedOffsets.subarray(0,proposedCount)
    weight+=targets.length
  }
  // Keep a weighted LRU and at most one oversized result.
  weight=Math.max(1,weight)
  if(weight<=impactCacheBudget){
    const previous=impactCache.get(r.id)
    if(previous)impactCacheWeight-=previous.weight
    impactCache.set(r.id,{revision:graphRevision,value,weight})
    impactCacheWeight+=weight
    while(impactCacheWeight>impactCacheBudget){
      const [key,entry]=impactCache.entries().next().value
      impactCache.delete(key);impactCacheWeight-=entry.weight
    }
  }else largeImpactEntry={id:r.id,value}
  return value
}
const rtl=r=>implementation(r).active
// Fetch only the window the user is approaching. The click still resolves
// the current link and controls navigation and highlighting.
function warmRelatedRtl(anchor){
  const file=anchor?.valid&&db.get(anchor.artifact)
  if(!file||file.artifactKind!=='rtl'||!Number.isInteger(file.lines))return
  const first=sourceWindowFirst(line(anchor),file.lines,page)
  sourceRows.warm('/api/lines/'+file.id+'/'+file.hash+'/'+first).catch(()=>{})
  svContextCache.warm(file,first)
  warmSourceMap(file.id,first,Math.min(page,file.lines-first+1))
}
// Preview only the first bounded window of a file approached in the picker.
// Opening still checks the selected artifact and its current revision.
function warmPickerFile(file){
  if(!file?.hash||!Number.isSafeInteger(file.lines)||file.lines<1)return
  sourceRows.warm('/api/lines/'+file.id+'/'+file.hash+'/1').catch(()=>{})
  warmSourceMap(file.id,1,Math.min(page,file.lines))
}
function relatedTarget(impact,id){
  if(!impact)return
  if(impact.positions)return impact.targets[impact.positions.get(id)]
  return impact.targets.find(target=>target.anchor?.id===id)
}
let mountedLinks=null
function updateRelatedLinks(owner,impact,offset,anchor){
  const bar=$('links')
  if(mountedLinks?.impact!==impact||mountedLinks.targets!==impact.targets||mountedLinks.offset!==offset){
    bar.innerHTML=linkBar(owner,impact,offset)
    const buttons=new Map()
    for(const button of bar.querySelectorAll('button[data-id]'))buttons.set(button.dataset.id,button)
    mountedLinks={impact,targets:impact.targets,offset,buttons}
  }
  const selected=mountedLinks.buttons.get(anchor?.id)
  if(selected===mountedLinks.selected)return
  mountedLinks.selected?.removeAttribute('aria-current')
  selected?.setAttribute('aria-current','true')
  mountedLinks.selected=selected
}
async function showImpactFiles(){
  const owner=db.get($('links').dataset.owner), result=owner&&implementation(owner)
  if(!result)return
  const impactId=result.remoteId||owner.id
  const dialog=document.createElement('dialog'),body=document.createElement('div')
  dialog.setAttribute('aria-label','関連範囲のファイル別一覧')
  const title=document.createElement('h2'),close=document.createElement('button'),status=document.createElement('p')
  const prev=document.createElement('button'),next=document.createElement('button'),back=document.createElement('button')
  title.textContent='関連範囲のファイル別一覧';close.textContent='閉じる';prev.textContent='前へ';next.textContent='次へ'
  back.textContent='ファイル一覧へ';back.hidden=true
  status.setAttribute('role','status');dialog.append(title,close,back,status,body,prev,next);document.body.append(dialog)
  const controller=new AbortController()
  const currentOwner=()=>!controller.signal.aborted&&$('links').dataset.owner===owner.id&&implementation(owner)===result
  let offset=0,loadVersion=0
  async function loadFiles(start){
    const version=++loadVersion
    prev.disabled=next.disabled=true;status.textContent='取得中…'
    try{
      const response=await fetch(browse+'impact-files/'+impactId+'?start='+start,{signal:controller.signal})
      if(!response.ok)throw Error('ファイル一覧を取得できません。')
      const page=await response.json()
      if(!currentOwner()||version!==loadVersion)return
      if(!back.hidden)return
      offset=page.offset;body.replaceChildren()
      status.textContent=page.total+' ファイル · '+page.targetCount+' 範囲 · 範囲未解決 '+page.unresolved
      for(const file of page.items){
        const item=document.createElement('button');item.type='button'
        item.textContent=(file.path||file.artifact)+' · '+file.count+' 範囲 / 有効 '+file.activeCount
        item.disabled=!file.count
        item.onclick=()=>loadRanges(file,0)
        body.append(item)
      }
      prev.disabled=offset===0;next.disabled=page.next==null
      prev.onclick=()=>loadFiles(Math.max(0,offset-100));next.onclick=()=>loadFiles(page.next)
    }catch(error){if(!controller.signal.aborted){status.textContent=error.message;prev.disabled=offset===0;next.disabled=true}}
  }
  async function loadRanges(file,start){
    const version=++loadVersion
    back.hidden=false;title.textContent='関連範囲のファイル別一覧 · '+(file.path||file.artifact)
    prev.disabled=next.disabled=true;status.textContent='取得中…';body.replaceChildren()
    try{
      const query=new URLSearchParams({artifact:file.artifact,start:String(start)})
      const response=await fetch(browse+'impact-files/'+impactId+'?'+query,{signal:controller.signal})
      if(!response.ok)throw Error('ファイル内の範囲を取得できません。')
      const page=await response.json()
      if(!currentOwner()||version!==loadVersion||back.hidden)return
      status.textContent=(page.offset+1)+'–'+(page.offset+page.items.length)+' / '+page.total+' 範囲'
      for(const range of page.items){
        const item=document.createElement('button')
        item.textContent=range.anchorId+(range.span?.startLine?' · L'+range.span.startLine:'')
        item.disabled=!range.active
        item.onclick=async()=>{
          item.disabled=true
          try{
            const offset=Math.floor(range.position/100)*100
            if(result.remoteId){
              const response=await fetch(browse+'impact/'+impactId+'?start='+offset,{signal:controller.signal})
              if(!response.ok)throw Error('関連範囲を取得できません。')
              const linked=await response.json()
              if(!currentOwner())return
              result.targets=linked.targets;result.offset=offset
            }
            if(!currentOwner())return
            linkOffset=offset
            updateRelatedLinks(owner,result,offset,rightKind==='rtl'&&!artifactTabs.current?rtlPrimaryAnchor:null)
            const link=[...$('links').querySelectorAll('[data-id]')].find(el=>el.dataset.id===range.anchorId)
            if(!link)throw Error('関連範囲が変わりました。')
            dialog.close();link.click()
          }catch(error){if(!controller.signal.aborted&&version===loadVersion)status.textContent=error.message}
          finally{item.disabled=!range.active}
        }
        body.append(item)
      }
      prev.disabled=start===0;next.disabled=page.next==null
      prev.onclick=()=>loadRanges(file,Math.max(0,start-100));next.onclick=()=>loadRanges(file,page.next)
    }catch(error){if(!controller.signal.aborted&&version===loadVersion)status.textContent=error.message}
  }
  back.onclick=()=>{back.hidden=true;title.textContent='関連範囲のファイル別一覧';loadFiles(0)}
  close.onclick=()=>dialog.close()
  dialog.addEventListener('close',()=>{controller.abort();dialog.remove()},{once:true})
  dialog.showModal();loadFiles(0)
}
function linkBar(r,result=implementation(r),offset=0){
  const {targets,direct,indirect,active}=result
  const total=result.targetCount??targets.length
  const count=total?'<small>'+total+' 範囲 · 有効 '+(result.activeCount??active?.length??0)+
    ' · 直接 '+direct+' · 子要求経由 '+indirect+'</small>'+
    '<button type="button" data-impact-files>ファイル別の範囲</button>':''
  const items=(result.remoteId?targets:targets.slice(offset,offset+100)).map(({anchor:a,refs,count,anyApproved,anyProposed,anyDirect,anyIndirect,anyActive,anyStale,roleCounts},index)=>{
    const ordinal=offset+index+1
    const position=ordinal+'/'+total
    const roles=roleCounts?Object.keys(roleCounts):[...new Set(refs.map(({ref})=>ref.role||'役割未登録'))]
    const detail=refs.slice(0,20).map(({ref,t,node})=>t.id+' / '+short(node)+' · '+(ref.role||'役割未登録')+' · '+t.reviewState).join(' | ')+
      (count>20?' | 他 '+(count-20)+' 件':'')
    const states=[[anyApproved,'承認済み'],[anyProposed,'候補'],[anyStale,'失効・要レビュー']]
      .filter(([present])=>present).map(([,name])=>name).join(' / ')||'状態未登録'
    if(!a?.valid)return '<small>'+position+' · '+states+' · 欠損・範囲未解決 · '+esc(detail)+'</small>'+
      (a?.id?'<button class="link-reason" data-link-reasons="'+(index+(result.remoteId?0:offset))+'">根拠</button>':'')
    const file=db.get(a.artifact)
    const direct=anyDirect??refs.some(x=>x.node.id===r.id)
    const origin=direct&&(anyIndirect??refs.some(x=>x.node.id!==r.id))?'直接・子要求経由':direct?'直接':'子要求経由'
    const label=position+' · '+states+' · '+origin+
      ' · '+(file?.path||a.artifact)+' L'+line(a)+' · '+roles.slice(0,4).map(role=>role+(roleCounts?' ('+roleCounts[role]+')':'')).join(' / ')+
      (roles.length>4?' 他'+(roles.length-4)+'役割':'')+' · rev '+(file?.revision??'未記録')
    const context='profile '+snapshot.profileId+' · snapshot '+snapshot.snapshotId+' · '+detail
    return '<button title="'+esc(context)+'" '+(anyActive===false?'disabled':'data-id="'+a.id+'"')+'>'+esc(label)+
      (indirect?' · '+refs.slice(0,10).map(x=>short(x.node)).join(', ')+(count>10?' 他'+(count-10)+'件':''):'')+
      '</button>'+
      '<button class="link-reason" data-link-reasons="'+(index+(result.remoteId?0:offset))+'" aria-label="'+a.id+' の関連理由">根拠</button>'
  }).join('')
  const page=total>100?'<div class="link-pages"><button data-link-page="-1" '+(offset===0?'disabled':'')+'>前へ</button><small>'+
    (offset+1)+'–'+Math.min(offset+100,total)+' / '+total+'</small><button data-link-page="1" '+
    (offset+100>=total?'disabled':'')+'>次へ</button></div>':''
  return count+(items||'関連付け未登録')+page
}
function interfaceBar(result){
  if(!result.components.length)return ''
  const cards=result.components.slice(0,20).map(({component,allApproved,direct,indirect,inherited,inheritedFrom})=>{
    const check=component.typedComponent?.rtlCheck
    const instance=component.typedComponent?.instanceCheck
    const entries=Object.entries(check?.ports||{}).map(([name,port])=>{
      const binding=instance?.ports?.[name]
      const rowStatus=port.status!=='matched'?port.status:
        (instance&&binding?.status!=='connected'?(binding?.status||'missing'): 'matched')
      return [name,{...port,binding:binding?.expression??null,bindingStatus:binding?.status||
        (instance?'missing':null),rowStatus}]
    })
    for(const [name,binding] of Object.entries(instance?.ports||{}))if(!Object.hasOwn(check?.ports||{},name))
      entries.push([name,{status:'unknown_port',rowStatus:binding.status,binding:binding.expression,
        bindingStatus:binding.status}])
    const mismatches=entries.filter(([,port])=>port.rowStatus!=='matched')
    const shown=[...mismatches.slice(0,100),...entries.filter(([,port])=>port.rowStatus==='matched')
      .slice(0,Math.max(0,100-Math.min(mismatches.length,100)))]
    const failed=check?.status==='mismatch'||instance?.status==='mismatch'
    const unavailable=check?.status!=='matched'||instance?.status==='unsupported'
    const status=failed?'差異あり':unavailable?'照合不能':'一致'
    const state=failed?'bad':unavailable?'unknown':'good'
    const label=check?.status==='matched'?entries.length+'端子':mismatches.length+'差異 / '+entries.length+'端子'
    const allocation=(allApproved?'割当承認済':'割当候補')+
      (inherited?' · 上位要求 '+inheritedFrom.map(id=>db.get(id)?.id||id).join(', ')+' からの割当候補':'')+
      (indirect?' · 子要求経由 '+indirect:'')+(direct?' · 直接 '+direct:'')
    const rows=shown.map(([name,port])=>'<div class="interface-row'+(port.rowStatus==='matched'?'':' port-diff')+'"><span>'+esc(name)+
      '</span><span>'+esc(port.direction??'—')+' · '+esc(port.width??'—')+'</span><span>'+esc(port.rtlDirection??'—')+
      ' · '+esc(port.rtlWidth??'—')+'</span>'+(instance?'<span>'+esc(port.binding??'—')+' · '+esc(port.bindingStatus||'missing')+'</span>':'')+
      '<span>'+esc(port.rowStatus==='matched'?'一致':port.rowStatus)+'</span></div>').join('')
    const more=entries.length>shown.length?'<small class="port-more">差異を優先して先頭'+shown.length+
      '端子を表示（全'+entries.length+'端子）</small>':''
    const instanceParameters=instance?.parameterMismatch?' · RTL parameter '+Object.entries(instance.parameters||{})
      .map(([key,value])=>key+'='+value).join(', ')+' / Component '+Object.entries(instance.expectedParameters||{})
      .map(([key,value])=>key+'='+value).join(', '):''
    const instanceLabel=instance?' · Instance '+instance.instance+' '+(instance.status==='matched'?'接続一致':
      instance.parameterMismatch?'parameter差異':'接続差異')+' ('+instance.path.join('.')+')'+instanceParameters:''
    return '<details class="interface-card"'+(failed?' open':'')+'><summary><strong>'+esc(component.id)+'　'+esc(component.title||'')+
      '</strong><span class="interface-state '+state+'">'+status+' · '+label+'</span><small>'+allocation+
      esc(instanceLabel)+'</small></summary><div class="interface-table'+(instance?' has-instance':'')+'"><div class="interface-head"><span>Port</span><span>仕様</span><span>RTL</span>'+
      (instance?'<span>接続信号</span>':'')+'<span>結果</span></div>'+
      rows+more+'</div></details>'
  }).join('')
  return cards+(result.components.length>20?'<small class="port-more">先頭20 Componentを表示（全'+result.components.length+'件）</small>':'')
}
function patterns(r){
  const remote=remotePatterns.get(r.id)
  if(remote)return remote.ids.map(id=>db.get(id)).filter(Boolean)
  if(patternCache.has(r.id)){
    const cached=patternCache.get(r.id)
    patternCache.delete(r.id);patternCache.set(r.id,cached)
    return cached.value
  }
  const linked=links(r.id,'verified_by').map(t=>db.get(t.to.id)).filter(p=>p?.kind==='VerificationPattern')
  const direct=patternsByRequirement.get(r.id)||[]
  const result=[...new Map([...linked,...direct].map(p=>[p.id,p])).values()]
  const weight=Math.max(1,result.length)
  if(weight<=patternCacheBudget){
    while(patternCacheWeight+weight>patternCacheBudget||patternCache.size>=patternCacheLimit){
      const [oldest,entry]=patternCache.entries().next().value
      patternCache.delete(oldest);patternCacheWeight-=entry.weight
    }
    patternCache.set(r.id,{value:result,weight})
    patternCacheWeight+=weight
  }
  return result
}
function sva(p,cp){
  if(deferredPatterns.has(p.id)){
    if(cp){
      if(selectedPattern===p.id&&selectedCheckpoint===cp)ensureRemoteField(p.id,'observed',cp,0)
      const first=deferredPatterns.get(p.id).get('observed/'+cp)?.approvedFirst||{}
      const anchors=[...Object.values(first),...loadedFieldAnchors(p.id,cp).map(item=>item.anchor)]
      return [...new Map(anchors.map(a=>[a.id,a])).values()]
    }
    return [...deferredPatterns.get(p.id).values()].filter(f=>f.kind==='observed')
      .flatMap(f=>[...Object.values(f.approvedFirst),...loadedFieldAnchors(p.id,f.field).map(i=>i.anchor)])
  }
  const key=p.id+'\0'+(cp||'')
  const cached=svaCache.get(key)
  if(cached){
    svaCache.delete(key);svaCache.set(key,cached)
    return cached.value
  }
  const value=[]
  const fields=observedByCheckpoint.get(p.id)
  for(const [field,traces] of checkpointEntries(fields,cp)){
    for(const id of traces){
      const anchor=db.get(id)
      if(anchor?.valid)value.push(anchor)
    }
  }
  const weight=Math.max(1,value.length)
  if(weight<=svaCacheBudget){
    svaCache.set(key,{value,weight})
    svaCacheWeight+=weight
    while(svaCacheWeight>svaCacheBudget){
      const [oldest,entry]=svaCache.entries().next().value
      svaCache.delete(oldest);svaCacheWeight-=entry.weight
    }
  }
  return value
}
const checks = ps=>[...new Set(ps.flatMap(p=>sva(p)))]
const anchorsOfKind=(anchors,kinds)=>anchors.filter(a=>kinds.includes(db.get(a.artifact)?.artifactKind))
function compareSourceAnchors(a,b){
  const x=a.snapshot.span,y=b.snapshot.span
  const p=db.get(a.artifact)?.path||'',q=db.get(b.artifact)?.path||''
  return (p<q?-1:p>q?1:0)||x.startLine-y.startLine||x.startColumn-y.startColumn||
    (a.id<b.id?-1:a.id>b.id?1:0)
}
function checkpointStimulusId(pattern,checkpoint){
  if(!checkpoint)return null
  const index=itemPosition(pattern.expected,checkpoint)
  return index<0?null:stimulusForCheckpoint(pattern,pattern.expected[index])?.id||null
}
function stimulusTraces(pattern,checkpoint,stimulusId){
  const links=outgoing.get(pattern.id+'/realized_by')||noTraces
  if(!checkpoint)return links
  return stimulusId?tracesForField(links,stimulusId):noTraces
}
function firstCandidateCheck(pattern,checkpoint,kinds=['sva','checker','coverage']){
  const includeStimulus=kinds.includes('test')||kinds.includes('uvm')
  const stimulusId=includeStimulus?checkpointStimulusId(pattern,checkpoint):null
  const deferred=deferredPatterns.get(pattern.id)
  let best=null
  const consider=anchor=>{
    if(anchor?.valid&&kinds.includes(db.get(anchor.artifact)?.artifactKind)&&
       (!best||compareSourceAnchors(anchor,best)<0))best=anchor
  }
  if(deferred){
    for(const field of verificationSummaries(deferred,checkpoint,includeStimulus,stimulusId)){
      for(const kind of kinds)consider(field.candidateFirst?.[kind])
      for(const item of loadedFieldAnchors(pattern.id,field.field,field.kind))if(!item.approved)consider(item.anchor)
    }
    return best
  }
  const key=graphRevision+'|'+pattern.id+'|'+(checkpoint||'')+'|'+kinds.join(',')
  if(candidateCheckCache.has(key))return candidateCheckCache.get(key)
  const approved=approvedVerificationByCheckpoint.get(pattern.id)
  for(const [field,ids] of checkpointEntries(observedByCheckpoint.get(pattern.id),checkpoint)){
    const approvedIds=new Set(approved?.get(field)||[])
    for(const id of ids)if(!approvedIds.has(id))consider(db.get(id))
  }
  if(includeStimulus){
    for(const trace of stimulusTraces(pattern,checkpoint,stimulusId)){
      if(trace.reviewState==='approved')continue
      for(const ref of trace.anchors)consider(db.get(ref.anchorId))
    }
  }
  candidateCheckCache.set(key,best)
  if(candidateCheckCache.size>256)candidateCheckCache.delete(candidateCheckCache.keys().next().value)
  return best
}
function approvedChecks(pattern,checkpoint,kinds=['sva','checker','coverage']){
  const includeStimulus=kinds.includes('test')||kinds.includes('uvm')
  const stimulusId=includeStimulus?checkpointStimulusId(pattern,checkpoint):null
  if(deferredPatterns.has(pattern.id)){
    const fields=deferredPatterns.get(pattern.id), result=[]
    for(const field of verificationSummaries(fields,checkpoint,includeStimulus,stimulusId)){
      for(const kind of kinds)if(field.approvedFirst[kind])result.push(field.approvedFirst[kind])
      for(const item of loadedFieldAnchors(pattern.id,field.field,field.kind)){
        if(item.approved&&kinds.includes(db.get(item.anchor.artifact)?.artifactKind))result.push(item.anchor)
      }
    }
    if(checkpoint){
      ensureRemoteField(pattern.id,'observed',checkpoint,0)
      if(stimulusId&&fields.has('stimulus/'+stimulusId))ensureRemoteField(pattern.id,'stimulus',stimulusId,0)
    }
    return [...new Map(result.map(a=>[a.id,a])).values()].sort(compareSourceAnchors)
  }
  const key='approved\0'+graphRevision+'\0'+pattern.id+'\0'+(checkpoint||'')+'\0'+kinds.join(',')
  if(largeApprovedChecks?.key===key)return largeApprovedChecks.value
  const cached=svaCache.get(key)
  if(cached){svaCache.delete(key);svaCache.set(key,cached);return cached.value}
  const fields=approvedVerificationByCheckpoint.get(pattern.id), result=[]
  for(const [field,ids] of checkpointEntries(fields,checkpoint)){
    // The approval map also contains realized_by entries keyed by stimulus ID.
    const observed=checkpoint&&includeStimulus?
      listMembership(observedByCheckpoint.get(pattern.id)?.get(field)||noTraces,graphRevision):null
    for(const id of ids){
      if(observed&&!observed.has(id))continue
      const anchor=db.get(id)
      if(anchor?.valid&&kinds.includes(db.get(anchor.artifact)?.artifactKind))result.push(anchor)
    }
  }
  if(stimulusId){
    for(const trace of stimulusTraces(pattern,checkpoint,stimulusId)){
      if(trace.reviewState!=='approved')continue
      for(const ref of trace.anchors){
        const anchor=db.get(ref.anchorId)
        if(anchor?.valid&&kinds.includes(db.get(anchor.artifact)?.artifactKind))result.push(anchor)
      }
    }
  }
  const value=[...new Set(result)].sort(compareSourceAnchors), weight=Math.max(1,value.length)
  if(weight<=svaCacheBudget){
    svaCache.set(key,{value,weight});svaCacheWeight+=weight
    while(svaCacheWeight>svaCacheBudget||svaCache.size>256){
      const [oldest,entry]=svaCache.entries().next().value
      svaCache.delete(oldest);svaCacheWeight-=entry.weight
    }
  }else largeApprovedChecks={key,value}
  return value
}

// The overview needs a small sample, even when one requirement or pattern
// has hundreds of thousands of links. Avoid materializing the full lists.
function* previewPatterns(owner){
  const remote=remotePatterns.get(owner)
  if(remote){
    for(const id of remote.ids.slice(0,256)){const p=db.get(id);if(p)yield p}
    return
  }
  let inspected=0
  for(const trace of links(owner,'verified_by')){
    if(++inspected>256)return
    const p=db.get(trace.to.id)
    if(p?.kind==='VerificationPattern')yield p
  }
  for(const p of (patternsByRequirement.get(owner)||[]).slice(0,256))yield p
}
function previewObserved(pattern){
  const result=[]
  let inspected=0
  for(const ids of observedByCheckpoint.get(pattern.id)?.values()||[]){
    for(const id of ids){
      if(++inspected>64||result.length===4)return result
      const anchor=db.get(id)
      const kind=anchor&&db.get(anchor.artifact)?.artifactKind
      if(anchor?.valid&&['sva','checker','coverage'].includes(kind)&&!result.includes(anchor))result.push(anchor)
    }
    if(inspected>=64)return result
  }
  return result
}

const line = a=>a.snapshot.span.startLine
const button = (id,label=id)=>'<button data-id="'+esc(id)+'">'+esc(label)+'</button>'
const short = r=>r.id.replace(/^REQ-/,'')
let persistWorkspace=()=>{}
let restoredNavigatorOpen=null
let restoredNavigatorWidth=null
let current=firstRequirement, follow=true, pinned=null, raw=true, assertions=false, selectionSync=false
let lastFollowedRtlOwner=null
const selectionContext=createSelectionContext({project:snapshot.projectId,profile:snapshot.profileId,
  revisionId:snapshot.snapshotId,snapshotId:snapshot.snapshotId,instance:snapshot.instanceId})
function selectWorkspaceTarget(target,originPaneId='workspace'){
  return selectionContext.select(target?.kind||'Requirement',target?.id,{
    originPaneId,revisionId:snapshot.snapshotId,scope:{projectId:snapshot.projectId??null,
      snapshotId:snapshot.snapshotId??null,profileId:snapshot.profileId??null,instanceId:snapshot.instanceId??null}})
}
window.addEventListener('sael:permission-revoked',()=>{
  selectionContext.revoke()
  sourcePrefetch.cancel()
},{once:true})
let lastPublishedSelection=null
const selectionChanges=createSelectionChangePublisher()
window.addEventListener('sael:condition-selection',event=>{
  const prior=selectionContext.value().revision
  const context=selectionContext.setCondition(event.detail)
  if(context.revision===prior)return
  publishSelectionContext(context,{originPaneId:'condition',interactionKind:'user'})
  recordView(lastJump)
})
function publishSelectionContext(context,interaction={}){
  const output=$('selection-context')
  output.textContent=describeSelection(context)
  output.title=[context.project,context.profile,context.revisionId].filter(Boolean).join(' · ')
  // Derived pane updates may publish the same selection again. Avoid sending
  // feedback events around the workspace for an unchanged selection.
  const key=JSON.stringify([context.project,context.profile,context.revisionId,context.instance,
    context.revision,context.primary,context.related,context.temporal,context.condition,context.panes,context.mode,context.comparison])
  if(key===lastPublishedSelection)return
  lastPublishedSelection=key
  const change=selectionChanges(context,interaction)
  window.dispatchEvent(new CustomEvent('sael:selection-context',{detail:context}))
  if(change)window.dispatchEvent(new CustomEvent('sael:selection-changed',{detail:change}))
}
let candidatePreview=false, candidateOwner=null, candidateFocus=null, rtlPrimaryAnchor=null
let workNav=null
bindLazyButton($('export-open'),async()=>{
  const {setupReviewExport}=await import('../services/review-export.js')
  setupReviewExport(snapshot,()=>current)
},error=>{$('notice').textContent=error.message})
let selectedPattern=null, selectedCheckpoint=null, matrixGap=null, leftPattern=false
let leftRtlFollow=false, leftRtlAnchor=null, leftRtlRanges=[], leftRtlJumpId=null, leftRtlPreviewOwner=null
let formattedMarkdown=true
const deepLink=readWorkspaceDeepLink(location.hash,snapshot)
const linkState=deepLink.params
if(deepLink.status==='scope-mismatch'){
  $('notice').textContent='URLのプロジェクトまたはプロファイルが起動中の設定と異なります。'
}else if(deepLink.status==='revision-mismatch'){
  $('notice').textContent='URLの版が現在のスナップショットと異なります。元の版を開くか、現在の版で対象を選び直してください。'
}
const requestedRequirement=linkState.get('req')
if(snapshot.windowed&&requestedRequirement&&!known.has(requestedRequirement)&&/^[A-Z][A-Z0-9_-]{0,199}$/.test(requestedRequirement)){
  try{await fetchWindow(requestedRequirement)}catch{}
}
const linked=db.get(requestedRequirement)||known.get(requestedRequirement)
const missingRequestedRequirement=Boolean(requestedRequirement&&linked?.kind!=='Requirement')
let pendingMissingRequirement=missingRequestedRequirement
if(snapshot.windowed&&linked?.kind==='Requirement')current=linked
if(snapshot.windowed)current=reqs.find(r=>r.id===linkState.get('req'))||current
if(linked?.kind==='Requirement'){
  current=linked
  if(linkState.get('rev')===snapshot.snapshotId){
    follow=linkState.has('follow')
    candidatePreview=linkState.get('preview')==='1'
    raw=linkState.has('raw')
    formattedMarkdown=linkState.get('format')!=='source'
    leftPattern=linkState.has('leftPattern')
    leftRtlFollow=linkState.has('leftRtl')
    assertions=linkState.has('sva')
    rightKind=linkState.get('right')|| (assertions?'sva':'rtl')
    selectedPattern=linkState.get('pattern')||null
    selectedCheckpoint=linkState.get('checkpoint')||null
    matrixGap=linkState.get('gap')||null
  }else $('notice').textContent='表示中の版が変わりました。要求と関連を確認してください。'
}
// Publish only after resolving the initial URL selection, including deep links.
publishSelectionContext(selectWorkspaceTarget(current,'initial'),{originPaneId:'initial',interactionKind:'restore'})
let evidencePatternRequest=null
function cancelEvidencePatternPage(){
  evidencePatternRequest?.abort()
  evidencePatternRequest=null
}
let swapped=false, stackedView=false, maxPane=null, restoring=false, restoreView=null, pos=-1, lastJump, urlTimer, linkOffset=0, linksImpact=null, linkRequest=null
if(linkState.get('rev')===snapshot.snapshotId){
  swapped=linkState.has('swapped')
  if(['spec','right'].includes(linkState.get('pane')))maxPane=linkState.get('pane')
}
const visits=[], panes=['spec','rtl','verification'], historySourcePositions=new Map()
// Restore the logical source positions before any initial render can start.
// Startup performs asynchronous reads later in this module, during which
// source loads may already run.
let reloadPositions=null,reloadTarget=null
const workspaceSessionContext={project:snapshot.projectId,profile:snapshot.profileId,
  snapshot:snapshot.snapshotId,instance:snapshot.instanceId??null}
let restoringReloadPositions=false
try{
  const saved=JSON.parse(sessionStorage.getItem('sael.source-reload')||'null')
  sessionStorage.removeItem('sael.source-reload')
  if(performance.getEntriesByType('navigation')[0]?.type==='reload'&&
    saved?.revision===snapshot.snapshotId&&saved.hash===location.hash){
    const parsed=saved.manifest?readWorkspaceManifest(saved.manifest,workspaceSessionContext):null
    if(parsed&&!parsed.ok)$('notice').textContent='前回の表示は別の版または未対応形式のため復元できません。'
    reloadTarget=parsed?.ok?parsed.manifest.target:null
    reloadPositions=resumePanes(parsed?.ok?parsed.manifest.positions:saved.manifest?{}:saved.positions)
    for(const [id,p] of Object.entries(reloadPositions)){
      if(p.art)historySourcePositions.set(id,{art:p.art,hash:p.hash,line:p.line,scroll:[p.x,p.offset]})
    }
    restoringReloadPositions=historySourcePositions.size>0
  }
}catch{}
let guideReady=false
const modeViews=new Map()
const modeRequirements=new Map()
let modeResume=null
function rememberModeView(){
  const mode=workModeFor(rightKind)
  modeRequirements.set(mode,current.id)
  const key=current.id+'|'+mode
  const pane=$('rtl'), source=mounted.get('rtl')
  let position=null
  if(source&&pane.contains(source.node)&&pane.getClientRects().length){
    const base=Number(pane.firstElementChild?.classList.contains('paging'))
    const top=pane.getBoundingClientRect().top
    const index=firstRowAfter(source.rows.length,i=>pane.children[base+i]?.getBoundingClientRect().bottom??0,top+1)
    const row=index>=0?pane.children[base+index]:null
    if(row)position={art:source.art,hash:source.hash,line:source.first+index,
      offset:row.getBoundingClientRect().top-top,x:pane.scrollLeft}
  }
  modeViews.delete(key)
  modeViews.set(key,{kind:rightKind,pattern:selectedPattern,checkpoint:selectedCheckpoint,
    scroll:$('verification').scrollTop,position})
  if(modeViews.size>64)modeViews.delete(modeViews.keys().next().value)
}
const workModes=setupWorkModes($('work-mode'),$('work-area'),kind=>{
  rememberModeView()
  const target=db.get(modeRequirements.get(kind))
  if(target?.kind==='Requirement'&&target.id!==current.id)choose(target)
  const view=modeViews.get(current.id+'|'+kind)
  modeResume=view?.position||null
  if(view){selectedPattern=view.pattern;selectedCheckpoint=view.checkpoint}
  setMobilePane('right')
  selectRightKind(view?.kind||kind,true)
  if(view&&!$('verification').hidden)$('verification').scrollTop=view.scroll
})
const ensureWorkflowNavigator=createLazyFeature(async()=>{
  const {setupWorkflowNavigator,scenarioPane}=await import('../components/workflow-navigator.mjs')
  return setupWorkflowNavigator($('workflow-navigator-open'),{context:{project:snapshot.projectId,profile:snapshot.profileId,snapshot:snapshot.snapshotId,session:snapshot.session,
    getSelection:()=>({requirement:current?.id,instance:snapshot.instanceId,pattern:selectedPattern,checkpoint:selectedCheckpoint})},activate:number=>{
    const kind=scenarioPane(number)
    if(kind)selectRightKind(kind,true)
  }})
})
bindLazyButton($('workflow-navigator-open'),ensureWorkflowNavigator,error=>{$('notice').textContent=error.message})
for(const [id,category] of [['flow-specification','specification'],['flow-design','design'],
  ['flow-verification','verification'],['flow-review','review']]){
  $(id).disabled=false
  $(id).onclick=async()=>{
    try{(await ensureWorkflowNavigator()).openCategory(category)}
    catch(error){$('notice').textContent=error.message}
  }
}
$('workflow-navigator-open').disabled=false
const engineeringToolsButton=document.createElement('button')
engineeringToolsButton.type='button'
engineeringToolsButton.textContent='工程別ツール'
$('workflow-navigator-open').after(engineeringToolsButton)
bindLazyButton(engineeringToolsButton,async()=>{
  const {setupEngineeringWorkspaces}=await import('../components/engineering-workspaces.mjs')
  setupEngineeringWorkspaces(engineeringToolsButton,{
    getContext:()=>({project:snapshot.projectId,snapshot:snapshot.snapshotId,
      profile:snapshot.profileId,requirement:current?.id}),
    selectPane:kind=>selectRightKind(kind,true)
  })
},error=>{$('notice').textContent=error.message})
const contextButton=document.createElement('button')
contextButton.type='button';contextButton.textContent='作業対象と根拠'
engineeringToolsButton.after(contextButton)
bindLazyButton(contextButton,async()=>{
  const {mountEngineeringContext}=await import('../features/workflow/engineering-context.mjs')
  const {mountTaskWorkEvidence}=await import('../features/workflow/task-work-evidence.mjs')
  const dialog=document.createElement('dialog'),host=document.createElement('div'),taskHost=document.createElement('div')
  dialog.setAttribute('aria-label','作業対象と根拠')
  dialog.style.cssText='width:min(1000px,94vw);max-height:88vh;overflow:auto'
  const close=document.createElement('button');close.textContent='閉じる';close.onclick=()=>dialog.close()
  dialog.append(taskHost,host,close);document.body.append(dialog)
  function contextForSelection(){
    if(current?.kind!=='Requirement')return null
    const anchors=spec(current).slice(0,256).map(a=>{
      const file=db.get(a.artifact)
      return file?.hash&&a.snapshot?.span?{id:a.id,artifact:a.artifact,path:file.path,
        hash:file.hash,span:a.snapshot.span}:null
    }).filter(Boolean)
    const links=[...previewPatterns(current.id)].slice(0,12).map(p=>({
      id:p.id,label:p.id+' · 検証パタン',area:'verification'}))
    return {snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,session:snapshot.session,requirementId:current.id,
      title:current.title,statement:current.statement,anchors,links,
      patterns:[...new Map([...previewPatterns(current.id)].map(p=>[p.id,p])).values()]}
  }
  const jumpSource=(a,ctx)=>{
    if(ctx.snapshotId!==snapshot.snapshotId||ctx.profileId!==snapshot.profileId)return
    dialog.close()
    window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact:a.artifact,
      hash:a.hash,span:a.span,search:true,relatedIds:[ctx.requirementId]}}))
  }
  const taskEvidence=mountTaskWorkEvidence(taskHost,{request:fetch,jumpSource,
    openTool:async(tool,ctx,pattern,checkpoint)=>{
      if(ctx.snapshotId!==snapshot.snapshotId||ctx.profileId!==snapshot.profileId||current?.id!==ctx.requirementId)return false
      if(tool==='rtl'){dialog.close();selectRightKind('rtl',true);return true}
      if(tool==='pattern'||tool==='verification-sources-open'){
        if(!pattern||!await selectCatalogPattern(pattern.id,ctx.requirementId))return false
        if(current?.id!==ctx.requirementId)return false
        if(checkpoint&&pattern.expected?.some(c=>c.id===checkpoint.id)){
          selectedCheckpoint=checkpoint.id;preserveSpecScroll=true;render()
        }
        if(tool==='pattern'){dialog.close();return true}
      }
      const control=$(tool)
      if(!control||control.disabled||control.hidden)return false
      dialog.close();control.click();return true
    }})
  const controller=mountEngineeringContext(host,{request:fetch,
    openArea:(area,ctx,link)=>{
      if(ctx.snapshotId!==snapshot.snapshotId||ctx.profileId!==snapshot.profileId)return
      const target=db.get(ctx.requirementId)||known.get(ctx.requirementId)
      if(target?.kind!=='Requirement')return
      dialog.close()
      if(current.id!==target.id)choose(target)
      if(area==='rtl'||area==='verification'){
        if(area==='verification'&&link)selectedPattern=link.id
        selectRightKind(area==='rtl'?'rtl':'pattern',true)
      }else{
        const id={review:'human-review-open',extract:'ai-planner-open',gap:'decision-preview-open',
          sequence:'timing-chart-open'}[area]
        const control=id&&$(id)
        if(control&&!control.disabled&&!control.hidden)control.click()
        else $('notice').textContent='この対象では関連する作業を開けません。'
      }
    },
    jumpSource
  })
  dialog.addEventListener('close',()=>taskEvidence.stop())
  window.addEventListener('sael:requirement-change',()=>{
    if(dialog.open){const ctx=contextForSelection();controller.update(ctx);taskEvidence.update(ctx)}
  })
  contextButton.onclick=()=>{const ctx=contextForSelection();controller.update(ctx);taskEvidence.update(ctx);dialog.showModal()}
},error=>{$('notice').textContent=error.message})
const externalViewsButton=document.createElement('button')
externalViewsButton.type='button';externalViewsButton.textContent='図・波形・MCP'
contextButton.after(externalViewsButton)
bindLazyButton(externalViewsButton,async()=>{
  const {mountExternalViews}=await import('../features/external-integration-views.mjs')
  const dialog=document.createElement('dialog'),host=document.createElement('div')
  dialog.setAttribute('aria-label','図・波形・MCP')
  dialog.style.cssText='width:min(900px,94vw);max-height:88vh;overflow:auto'
  const close=document.createElement('button');close.textContent='閉じる';close.onclick=()=>dialog.close()
  const firstPage=document.createElement('button'),earlier=document.createElement('button'),more=document.createElement('button'),pageLabel=document.createElement('span')
  firstPage.textContent='先頭の範囲ページ';earlier.textContent='前の範囲ページ';more.textContent='次の範囲ページ'
  dialog.append(host,firstPage,earlier,pageLabel,more,close);document.body.append(dialog)
  mountExternalViews(host,{request:fetch,getContext:()=>({snapshotId:snapshot.snapshotId,
    profileId:snapshot.profileId,session:snapshot.session})})
  externalViewsButton.onclick=()=>dialog.showModal()
},error=>{$('notice').textContent=error.message})
const securityPreviewButton=document.createElement('button')
securityPreviewButton.type='button';securityPreviewButton.textContent='診断と機密情報'
externalViewsButton.after(securityPreviewButton)
bindLazyButton(securityPreviewButton,async()=>{
  const {mountSecurityPreview}=await import('../features/security-confidentiality.mjs')
  const dialog=document.createElement('dialog'),host=document.createElement('div')
  dialog.setAttribute('aria-label','診断と機密情報')
  const close=document.createElement('button');close.textContent='閉じる';close.onclick=()=>dialog.close()
  dialog.append(host,close);document.body.append(dialog)
  mountSecurityPreview(host,{getEntries:()=>[...new Set([...document.querySelectorAll('#notice, [role="alert"]')]
    .filter(node=>!dialog.contains(node)).map(node=>node.textContent.trim()).filter(Boolean))].slice(0,100)})
  securityPreviewButton.onclick=()=>dialog.showModal()
},error=>{$('notice').textContent=error.message})
const focusButton=document.createElement('button')
focusButton.type='button';focusButton.textContent='比較根拠'
contextButton.after(focusButton)
bindLazyButton(focusButton,async()=>{
  const {mountComparisonFocus}=await import('../features/workflow/comparison-focus.mjs')
  const {comparisonDockPages}=await import('../features/workflow/comparison-dock.mjs')
  const dialog=document.createElement('dialog'),host=document.createElement('div')
  dialog.setAttribute('aria-label','比較対象と判断根拠')
  dialog.style.cssText='width:min(1000px,94vw);max-height:90vh;overflow:auto'
  const close=document.createElement('button');close.textContent='閉じる';close.onclick=()=>dialog.close()
  dialog.append(host,close);document.body.append(dialog)
  const jump=(anchor,ctx)=>{
    if(!anchor?.span||ctx.snapshotId!==snapshot.snapshotId||ctx.profileId!==snapshot.profileId)return
    dialog.close()
    if(anchor.artifact&&db.get(anchor.artifact)?.artifactKind==='rtl')selectRightKind('rtl',true)
    window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact:anchor.artifact,
      hash:anchor.hash,span:anchor.span,search:true,relatedIds:[ctx.requirementId]}}))
  }
  const focus=mountComparisonFocus(host,{request:fetch,sessionId:snapshot.session||'',jumpEvidence:jump,jumpPair:(pair,ctx)=>jump(pair.rtl,ctx)})
  let comparisonRequest=null,iterator=null,pages=[],pageIndex=-1,pageBase=0,finished=false,busy=false
  function controls(){
    firstPage.disabled=busy||pageBase===0&&pageIndex<=0
    earlier.disabled=busy||pageIndex<=0
    more.disabled=busy||(finished&&pageIndex>=pages.length-1)
    pageLabel.textContent=pageIndex<0?'':(' ページ '+(pageBase+pageIndex+1)+(finished?' · 取得完了':' '))
  }
  function showPage(index){
    pageIndex=index
    focus.update(pages[index])
    controls()
  }
  async function advance(){
    if(busy||!iterator)return
    if(pageIndex+1<pages.length){showPage(pageIndex+1);return}
    if(finished)return
    const controller=comparisonRequest,active=iterator
    busy=true;controls()
    try{
      const next=await active.next()
      if(controller.signal.aborted||comparisonRequest!==controller)return
      if(next.done){finished=true;return}
      finished=next.value.done
      if(finished&&!next.value.pairs.length&&pages.length)return
      // Keep recent pages bounded while retaining a path back through them.
      pages.push(next.value)
      if(pages.length>8){pages.shift();pageIndex--;pageBase++}
      showPage(pages.length-1)
    }catch(error){
      if(!controller.signal.aborted&&comparisonRequest===controller){
        finished=true
        focus.update({...contextForError(),warnings:[{severity:'error',message:error.message}]})
      }
    }finally{
      if(comparisonRequest===controller){busy=false;controls()}
    }
  }
  function contextForError(){
    return {snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,requirementId:current?.id}
  }
  function update(){
    comparisonRequest?.abort()
    comparisonRequest=null;iterator=null;pages=[];pageIndex=-1;pageBase=0;finished=false;busy=false;controls()
    if(current?.kind!=='Requirement')return focus.update(null)
    const owner=current,controller=comparisonRequest=new AbortController()
    const context={snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,
      requirementId:owner.id,instance:snapshot.instanceId,condition:owner.applicability?.condition}
    focus.update({...context,warnings:[{severity:'info',message:'対応範囲を取得中です。'}]})
    iterator=comparisonDockPages({...context,resolveArtifact:id=>db.get(id),get:async path=>{
      const response=await fetch(browse+path,{signal:controller.signal})
      if(!response.ok)throw Error('対応範囲を取得できません。対象版を確認してください。')
      return response.json()
    }})
    void advance()
  }
  firstPage.onclick=()=>{if(!busy){update()}}
  earlier.onclick=()=>{if(pageIndex>0)showPage(pageIndex-1)}
  more.onclick=()=>void advance()
  dialog.addEventListener('close',()=>{comparisonRequest?.abort();comparisonRequest=null;iterator=null})
  window.addEventListener('sael:requirement-change',()=>{if(dialog.open)update()})
  focusButton.onclick=()=>{update();dialog.showModal()}
},error=>{$('notice').textContent=error.message})
const workGuide=setupWorkGuide({project:snapshot.projectId,profile:snapshot.profileId,revision:snapshot.snapshotId,instance:snapshot.instanceId},{
  tabs(){return {left:specTabs.serialize(),right:artifactTabs.serialize()}},
  positions(){
    const result={}
    for(const id of ['spec','rtl','verification']){
      const pane=$(id),view=mounted.get(id)
      if(!pane.getClientRects().length)continue
      const x=pane.scrollLeft,y=pane.scrollTop
      if(!view||!pane.contains(view.node)){
        if(id==='verification')result[id]={x,y}
        continue
      }
      const base=Number(pane.firstElementChild?.classList.contains('paging'))
      const top=pane.getBoundingClientRect().top
      const index=firstRowAfter(view.rows.length,i=>pane.children[base+i]?.getBoundingClientRect().bottom??0,top+1)
      const row=index>=0?pane.children[base+index]:null
      if(row)result[id]={art:view.art,hash:view.hash,line:view.first+index,
        offset:row.getBoundingClientRect().top-top,x,y}
    }
    return result
  },
  pick(){
    const jump=$('jump');jump.focus()
    try{jump.showPicker?.()}catch{}
  },
  next(){
    const action=guideAction(rightKind,guideReady,selectedPattern,selectedCheckpoint)[0]
    if(action==='rtl'){
      // The guide explicitly labels candidate preview. Opening it never
      // approves the link or changes the source files.
      if(!$('candidate-preview').hidden&&!candidatePreview){
        $('candidate-preview').click()
        return
      }
      const candidate=$('links').querySelector('button[data-id]')
      if(candidate){candidate.focus();candidate.scrollIntoView({block:'nearest'})}
      else $('spec-trace-open').click()
    }else if(action==='checkpoint'){
      const button=document.querySelector('#verification .cp-select')
      if(button)button.focus()
      else $('status').textContent='この要求に検証チェックポイントはありません。'
    }else{
      const select=$('right-kind');select.value=action;select.dispatchEvent(new Event('change',{bubbles:true}))
      select.focus()
    }
  }
})
document.addEventListener('scroll',event=>{
  if(['spec','rtl','verification'].includes(event.target?.id))workGuide.capture()
},true)
for(const event of ['pointerdown','keydown','wheel','touchstart']){
  document.addEventListener(event,()=>{
    workGuide.discard();modeResume=null
    if(restoringReloadPositions){restoringReloadPositions=false;historySourcePositions.clear()}
  },{capture:true,passive:true})
}
const historySession=crypto.randomUUID()
let historySerial=0
function bookmark(push=false, key=null){
  if(accessRevoked||!snapshot.snapshotId||pendingMissingRequirement)return
  const url=new URLSearchParams({project:snapshot.projectId,profile:snapshot.profileId,
    req:current.id,rev:snapshot.snapshotId})
  if(follow)url.set('follow','1')
  if(candidatePreview)url.set('preview','1')
  if(pinned)url.set('pin',pinned.id)
  if(swapped)url.set('swapped','1')
  if(stackedView)url.set('layout','stacked')
  if(threePane)url.set('three','1')
  if(maxPane)url.set('pane',maxPane)
  if(raw)url.set('raw','1')
  if(!formattedMarkdown)url.set('format','source')
  if(leftPattern)url.set('leftPattern','1')
  if(leftRtlFollow)url.set('leftRtl','1')
  if(assertions)url.set('sva','1')
  if(rightKind!=='rtl')url.set('right',rightKind)
  if(selectedPattern)url.set('pattern',selectedPattern)
  if(selectedCheckpoint)url.set('checkpoint',selectedCheckpoint)
  if(matrixGap)url.set('gap',matrixGap)
  if(lastJump?.id?.startsWith('JUMP-')&&lastJump.artifact&&lastJump.snapshot?.span){
    const s=lastJump.snapshot.span
    url.set('file',lastJump.artifact)
    for(const [key,value] of Object.entries({sl:s.startLine,sc:s.startColumn,el:s.endLine,ec:s.endColumn}))
      url.set(key,value)
  }else if(lastJump?.id)url.set('anchor',lastJump.id)
  workGuide.save(url.toString())
  const state=key?{saelView:key}:window.history.state
  if(push)window.history.pushState(state,'','#'+url)
  else window.history.replaceState(state,'','#'+url)
}
function storeScroll(){
  if(pos<0)return
  const view=visits[pos]
  view.scroll=panes.map(id=>[$(id).scrollLeft,$(id).scrollTop])
  const focused=document.activeElement
  view.paneFocus=null
  for(const id of panes)selectionContext.paneView(id,{scrollLeft:$(id).scrollLeft,scrollTop:$(id).scrollTop})
  for(const id of panes){
    if(focused?.id&&$(id).contains(focused)){
      view.paneFocus={pane:id,id:focused.id}
      selectionContext.paneView(id,{focusId:focused.id})
      break
    }
  }
  view.sourcePositions=Object.create(null)
  for(const id of panes){
    const source=mounted.get(id),pane=$(id)
    if(!source||!pane.contains(source.node))continue
    const position=visibleSourcePosition(pane,source.first)
    if(position)view.sourcePositions[id]={...position,art:source.art,hash:source.hash}
  }
}
function recordView(jump){
  if(accessRevoked)return
  const priorAnchor=lastJump?.id
  lastJump=jump
  if(priorAnchor!==jump?.id)window.dispatchEvent(new CustomEvent('sael:anchor-selection-change'))
  if(!restoring){
    const prev=visits[pos]
    if(!prev||prev.current!==current||prev.raw!==raw||prev.follow!==follow||prev.selectionSync!==selectionSync||prev.candidatePreview!==candidatePreview||
       prev.pinned!==pinned||temporalVisitIdentity(prev.selectionCheckpoint?.temporal)!==temporalVisitIdentity(selectionContext.value().temporal)||JSON.stringify(prev.selectionCheckpoint?.condition??null)!==JSON.stringify(selectionContext.value().condition)||prev.swapped!==swapped||prev.stackedView!==stackedView||prev.threePane!==threePane||prev.assertions!==assertions||prev.rightKind!==rightKind||
       prev.selectedPattern!==selectedPattern||prev.selectedCheckpoint!==selectedCheckpoint||prev.leftPattern!==leftPattern||
       prev.leftRtlFollow!==leftRtlFollow||prev.leftRtlPreviewOwner!==leftRtlPreviewOwner||prev.matrixGap!==matrixGap||prev.jump!==jump||
       prev.tabId!==(artifactTabs.current?.id||null)||prev.specTabId!==(specTabs.current?.id||null)||prev.maxPane!==maxPane){
      // Layout changes update the current visit. Target and work changes create a visit.
      const layoutOnly=!!prev&&prev.current===current&&prev.raw===raw&&prev.follow===follow&&
        prev.candidatePreview===candidatePreview&&prev.pinned===pinned&&
        temporalVisitIdentity(prev.selectionCheckpoint?.temporal)===temporalVisitIdentity(selectionContext.value().temporal)&&JSON.stringify(prev.selectionCheckpoint?.condition??null)===JSON.stringify(selectionContext.value().condition)&&prev.assertions===assertions&&
        prev.rightKind===rightKind&&prev.selectedPattern===selectedPattern&&prev.selectedCheckpoint===selectedCheckpoint&&
        prev.leftPattern===leftPattern&&prev.leftRtlFollow===leftRtlFollow&&prev.leftRtlPreviewOwner===leftRtlPreviewOwner&&
        prev.matrixGap===matrixGap&&prev.jump===jump&&prev.tabId===(artifactTabs.current?.id||null)&&
        prev.specTabId===(specTabs.current?.id||null)
      storeScroll()
      const key=layoutOnly?prev.key:historySession+'-'+(++historySerial)
      const visit={key,current,raw,follow,selectionSync,candidatePreview,pinned,swapped,stackedView,threePane,
        priorCompare,priorRightKind,priorThreeLeft,assertions,rightKind,selectedPattern,selectedCheckpoint,leftPattern,leftRtlFollow,
        leftRtlAnchor:leftRtlPreviewOwner?null:leftRtlAnchor,leftRtlPreviewOwner,matrixGap,jump,
        tabId:artifactTabs.current?.id||null,specTabId:specTabs.current?.id||null,maxPane,
        selectionCheckpoint:selectionContext.checkpoint(),...(layoutOnly?{scroll:prev.scroll,sourcePositions:prev.sourcePositions,paneFocus:prev.paneFocus}:{})}
      if(layoutOnly)visits[pos]=visit
      else visits.splice(++pos,Infinity,visit)
      if(visits.length>128){visits.shift();pos--}
      bookmark(!layoutOnly&&pos>0,key)
    }else if(prev){
      // Keep local cursor and pane state current without adding a visit.
      prev.selectionCheckpoint=selectionContext.checkpoint()
    }
  }
  $('back').disabled=pos<=0
  $('next').disabled=pos===visits.length-1
  syncMultiPanePanel()
  clearTimeout(urlTimer)
  urlTimer=setTimeout(()=>bookmark(),80)
  $('workspace').classList.toggle('swapped',swapped)
  $('workspace').classList.toggle('max-spec',maxPane==='spec')
  $('workspace').classList.toggle('max-right',maxPane==='right')
  for(const b of document.querySelectorAll('[data-max-pane]')){
    b.textContent=maxPane===b.dataset.maxPane?'縮小':'最大化'
    b.setAttribute('aria-pressed',String(maxPane===b.dataset.maxPane))
  }
  $('swap').classList.toggle('on',swapped)
}
async function restore(index){
  restoringReloadPositions=false
  cancelNavigation()
  const view=visits[index]
  if(!view)return
  // History can contain previously authorized source positions. Recheck the
  // session and revision before restoring any cached layout or selection.
  const access=restoreAccessController=new AbortController(), intent=navigation
  try{
    const params=new URLSearchParams({profile:snapshot.profileId})
    const response=await fetch('/api/v1/snapshots/current?'+params,{
      signal:access.signal,cache:'no-store',headers:{'X-SAEL-Session':snapshot.session||''}})
    if(intent!==navigation||access.signal.aborted)return
    if(response.status===401||response.status===403){window.dispatchEvent(new Event('sael:permission-revoked'));return}
    const body=await response.json()
    if(intent!==navigation||access.signal.aborted)return
    if(!response.ok||body.data?.snapshotId!==snapshot.snapshotId||body.data?.profileId!==snapshot.profileId){
      $('notice').textContent='履歴の版またはプロファイルを確認できません。最新版を読み込んでください。'
      $('fresh').hidden=false;bookmark(false,visits[pos]?.key);return
    }
  }catch(error){
    if(!access.signal.aborted&&intent===navigation){
      $('notice').textContent='履歴のアクセス権を確認できません。接続を確認してください。'
      bookmark(false,visits[pos]?.key)
    }
    return
  }finally{if(restoreAccessController===access)restoreAccessController=null}
  // Resolve the target before applying any saved layout, focus or source positions.
  // A failed or superseded lookup must leave the current workspace intact.
  const targetId=view.current?.id
  const resolveController=restoreAccessController=new AbortController()
  try{
    if(!targetId)throw Error('履歴の対象がありません。')
    if(snapshot.windowed&&!loaded.has(targetId))await fetchWindow(targetId,resolveController.signal)
    if(intent!==navigation||resolveController.signal.aborted||accessRevoked)return
    if((db.get(targetId)||known.get(targetId))?.kind!=='Requirement')throw Error('履歴の要求を解決できません。')
  }catch(error){
    if(intent===navigation&&!resolveController.signal.aborted&&!accessRevoked){
      $('notice').textContent='履歴の対象を復元できません。現在の表示を維持します。 '
      const retry=document.createElement('button');retry.type='button';retry.textContent='復元を再試行'
      retry.onclick=()=>{if(intent===navigation)restore(index)}
      $('notice').append(retry);bookmark(false,visits[pos]?.key)
    }
    return
  }finally{if(restoreAccessController===resolveController)restoreAccessController=null}
  // Resolve the requested pattern before changing any panes, focus, or history.
  // The current workspace remains usable if the lookup fails or is superseded.
  if(view.selectedPattern&&remotePatterns.has(targetId)&&!remotePatterns.get(targetId).ids.includes(view.selectedPattern)){
    const controller=restoreAccessController=new AbortController()
    try{
      if(!await fetchPatternPage(targetId,{pattern:view.selectedPattern},controller.signal,true))return
    }catch(error){
      if(intent!==navigation||controller.signal.aborted||accessRevoked)return
      const notice=$('notice'),retry=document.createElement('button')
      notice.textContent=error.message+' · 履歴のパタンを復元できません。現在の表示を維持します。 '
      retry.type='button';retry.textContent='復元を再試行'
      retry.onclick=()=>{if(intent===navigation)restore(index)}
      notice.append(retry);bookmark(false,visits[pos]?.key)
      return
    }finally{if(restoreAccessController===controller)restoreAccessController=null}
    if(intent!==navigation||controller.signal.aborted||accessRevoked)return
  }
  storeScroll()
  pos=index
  for(const [id,position] of Object.entries(view.sourcePositions||{}))historySourcePositions.set(id,position)
  artifactTabs.activate(view.tabId)
  artifactTabs.invalidate()
  specTabs.activate(view.specTabId)
  specTabs.invalidate()
  for(const position of Object.values(view.sourcePositions||{})){
    artifactTabs.restorePosition(position);specTabs.restorePosition(position)
  }
  ;({current,raw,follow,candidatePreview=false,pinned,swapped,stackedView=false,maxPane,assertions,rightKind,selectedPattern,selectedCheckpoint,leftPattern=false,leftRtlFollow=false,leftRtlAnchor=null,matrixGap}=view)
  selectionSync=view.selectionSync===true&&!follow
  if(!selectionContext.restore(view.selectionCheckpoint)){
    selectWorkspaceTarget(current,'history')
    selectionContext.mode(rightKind)
  }
  publishSelectionContext(selectionContext.value(),{originPaneId:'history',interactionKind:'restore'})
  leftRtlPreviewOwner=null;leftRtlJumpId=null;leftRtlRanges=[]
  if(threePane)setThreePane(false,false)
  const bounds=$('workspace').getBoundingClientRect()
  if(view.threePane&&rightKind==='rtl'&&threePaneAvailable(bounds.width,bounds.height)){
    setThreePane(true,false);priorCompare=view.priorCompare;priorRightKind=view.priorRightKind
    if(view.priorThreeLeft)priorThreeLeft=view.priorThreeLeft
  }
  stackedView=view.stackedView||false
  splitLayout.setOrientation(stackedView)
  candidateOwner=null
  restoring=true
  restoreView=view
  const token=navigation
  scheduleRender(view.tabId||view.specTabId?undefined:view.jump)
}
window.addEventListener('pagehide',()=>{
  if(accessRevoked||workGuide.leaving())return
  bookmark();workGuide.flush();storeScroll()
  const positions={}
  for(const [id,p] of Object.entries(visits[pos]?.sourcePositions||{})){
    positions[id]={art:p.art,hash:p.hash,line:p.line,offset:p.scroll[1],x:p.scroll[0],y:0}
  }
  try{
    sessionStorage.setItem('sael.source-reload',JSON.stringify({
      revision:snapshot.snapshotId,hash:location.hash,positions,
      manifest:createWorkspaceManifest(workspaceSessionContext,current?.id,positions)}))
  }catch{}
})
window.addEventListener('popstate',event=>{
  if(accessRevoked){window.history.replaceState(null,'',location.pathname+location.search);return}
  const index=visits.findIndex(view=>view.key===event.state?.saelView)
  if(index>=0){
    if(index!==pos)restore(index)
    // Forward can return to the displayed visit while an earlier Back is
    // still awaiting its access check. Supersede that pending restoration.
    else if(restoreAccessController)cancelNavigation()
  }
  else location.reload() // Recover from the URL when the in-memory history expired.
})
function moveHistory(index){
  if(index<0||index>=visits.length)return
  if(window.history.state?.saelView===visits[pos]?.key)window.history.go(index-pos)
  else restore(index)
}
const order=new Map(reqs.map((r,i)=>[r.id,i]))
const catalogOrder=new Map((snapshotKinds.get('Requirement')||[]).map((r,i)=>[r.id,i]))
const windowSize=48
let start=-1
function displayList(r){
  const pane=$('spec'), index=order.get(r.id)
  if(snapshot.windowed&&index===undefined&&catalogOrder.has(r.id)){
    pane.innerHTML='<article class="active"><small>'+esc(r.id)+'</small><strong>'+esc(r.title)+'</strong>'+esc(r.statement||'')+'</article>'
    return
  }
  if(index===undefined&&snapshot.windowed){
    pane.innerHTML='<article><small>'+esc(r.id)+'</small><strong>'+esc(r.title)+'</strong>'+esc(r.statement||'')+'</article>'
    return
  }
  if(start<0||index<start||index>=start+windowSize||renderedListRevision!==listRevision){
    start=Math.max(0,Math.min(reqs.length-windowSize,index-16))
    const slice=reqs.slice(start,start+windowSize)
    pane.innerHTML=(start?button('prevReq','↑ 前の要求'):'')+slice.map(q=>
      '<article tabindex="0" role="button" aria-label="要求 '+esc(q.id)+' '+esc(q.title)+'" data-id="'+q.id+'" class="'+(q.parent?'child':'')+'"><small>'+q.id+
      (spec(q).length?'　·　L'+line(spec(q)[0]):Object.hasOwn(q,'sourceAnchors')?'　版不一致':'　詳細読込前')+'</small><strong>'+esc(q.title)+'</strong>'+esc(q.statement||'')+'</article>').join('')+
      (start+windowSize<reqs.length?button('nextReq','↓ 次の要求'):'')
    renderedListRevision=listRevision
  }
  pane.querySelector('.active')?.classList.remove('active')
  pane.children[index-start+Number(start>0)].classList.add('active')
}
let optionKeys, extraOption=null
function options(list){
  extraOption=null
  optionKeys=new Set(list.map(r=>r.id))
  $('jump').innerHTML=list.map(r=>'<option value="'+r.id+'">'+r.id+'　'+esc(r.title)+'</option>').join('')
}
function ensureJumpOption(r){
  if(optionKeys.has(r.id))return
  if(extraOption){
    optionKeys.delete(extraOption.value)
    extraOption.remove()
  }
  extraOption=new Option(r.id+'　'+r.title,r.id)
  $('jump').prepend(extraOption)
  optionKeys.add(r.id)
}
options(reqs.slice(0,100))
if(reqs.length>100){
  const search=document.createElement('input')
  search.type='search'
  search.placeholder='要求ID・名称で検索'
  $('jump').before(search)
  let searchTicket=0, searchTimer
  worker.addEventListener('message',({data})=>{
    if(data?.type!=='search'||data.ticket!==searchTicket)return
    options(data.items)
    $('jump').selectedIndex=-1
  })
  search.oninput=()=>{
    clearTimeout(searchTimer)
    const ticket=++searchTicket,term=search.value
    searchTimer=setTimeout(()=>worker.postMessage({type:'search',ticket,term}),80)
  }
  search.onkeydown=e=>{if(e.key==='Enter'&&$('jump').options.length){
    const item=db.get($('jump').options[0].value)||known.get($('jump').options[0].value)
    if(item)choose(item)
  }}
}
// Keep input handling separate from painting. A burst of selections paints
// only the last state once per frame, and no synchronous render is duplicated.
let renderPending=false
let pendingJump=null
let lastAutoRTL=null
let explicitRTL=null
let lastAutoSVA=null
let lastAutoTest=null
let explicitSVA=null
let explicitTest=null
function scheduleRender(jump){
  pendingJump=jump
  if(renderPending)return
  renderPending=true
  // Coalesce changes made by the current event handler without waiting for
  // another animation frame before starting source reads and DOM updates.
  queueMicrotask(cycle)
}
function cycle(){
  renderPending=false
  if(snapshot.windowed&&!loaded.has(current.id)){
    const selected=current, token=navigation
    const selectionTicket=selectionContext.begin('requirement-window',{target:selected.id,
      targetKind:selected.kind||'Requirement',targetRevision:typeof snapshot.snapshotId==='string'?snapshot.snapshotId:null,
      range:{representation:'compact'}})
    pendingJump=null
    pendingWindow=new AbortController()
    $('review-open').disabled=true
    $('status').textContent=selected.id+'　関連を取得中…'
    fetchWindow(selected.id,AbortSignal.any([pendingWindow.signal,selectionTicket.signal])).then(()=>{
      if(token===navigation&&current===selected&&selectionContext.accepts(selectionTicket)){
        selectionContext.finish(selectionTicket,'ok')
        pendingWindow=null
        $('review-open').disabled=false
        scheduleRender()
      }
    }).catch(error=>{
      if(token===navigation&&current===selected&&selectionContext.accepts(selectionTicket)){
        selectionContext.finish(selectionTicket,error.name==='AbortError'?'cancelled':'failed')
        cancelNavigation()
        $('jump').value=current.id
        failedWindow()
      }
    })
    return
  }
  const jump=pendingJump
  pendingJump=null
  const started=renderMetrics?performance.now():0
  render(jump)
  if(renderMetrics)window.dispatchEvent(new CustomEvent('sael:render-phase',{
    detail:{phase:'render',ms:performance.now()-started}}))
}
function choose(r,keepIntent=null,originPaneId='workspace',interactionKind='user'){
  candidateFocus=null
  workGuide.start()
  workGuide.discard()
  hitFromSearch=false
  explicitRTL=null
  explicitTest=null
  lastAutoRTL=null
  explicitSVA=null
  lastAutoSVA=null
  lastAutoTest=null
  workNav?.select(r.id)
  if(r?.kind==='Requirement')setMobilePane('spec')
  clearSearchHighlight()
  hitRequest++
  hitController?.abort()
  hitController=null
  cancelNavigation(keepIntent)
  if(current?.id!==r?.id){selectedPattern=null;selectedCheckpoint=null}
  matrixGap=null
  current=r
  publishSelectionContext(selectWorkspaceTarget(r,originPaneId),{originPaneId,interactionKind})
  if(renderMetrics)window.dispatchEvent(new CustomEvent('sael:selection-start',{detail:{id:r.id,epoch:++metricSelectionEpoch}}))
  window.dispatchEvent(new CustomEvent('sael:requirement-change'))
  for(const [id,request] of requests)if(id!=='rtl'||!pinned)request.abort()
  // Start the resolved specification read while the relationship window is
  // loading. The full render replaces this single-range preview on hydration.
  const preview=r.sourcePreview
  if(snapshot.windowed&&!loaded.has(r.id)&&preview?.valid&&raw&&!leftPattern&&!specTabs.current){
    const file=db.get(preview.artifact)
    if(file){
      const first=sourceWindowFirst(line(preview),file.lines,page)
      const count=Math.min(page,file.lines-first+1)
      sourceRows.warm('/api/lines/'+file.id+'/'+file.hash+'/'+first).catch(()=>{})
      warmSourceMap(file.id,first,count)
      warmFenceContext(file,first)
    }
    load('spec',preview.artifact,[preview],line(preview))
  }
  scheduleRender()
}
const syntaxWindows=new WeakMap()
function syntaxForWindow(rows,initial={}){
  const key=Number(!!initial.block)*2+Number(!!initial.string)
  let variants=syntaxWindows.get(rows)
  if(!variants){variants=new Map();syntaxWindows.set(rows,variants)}
  if(!variants.has(key))variants.set(key,svWindowAnalysis(rows,initial))
  return variants.get(key)
}
async function prepareSyntaxForWindow(rows,initial,signal){
  const key=Number(!!initial.block)*2+Number(!!initial.string)
  let variants=syntaxWindows.get(rows)
  if(!variants){variants=new Map();syntaxWindows.set(rows,variants)}
  if(variants.has(key))return variants.get(key)
  const analysis=await prepareSvAnalysis(rows,initial,signal)
  if(!signal.aborted)variants.set(key,analysis)
  return analysis
}
const mounted=new Map()
const sourceLocations=setupSourceLocations({spec:$('spec'),rtl:$('rtl'),verification:$('verification')},id=>mounted.get(id),
  (id,view,anchor)=>load(id,view.art,view.inputActive,anchor.snapshot.span.startLine,false,null,view.archiveFile))
const svFolding=setupSvFolding({button:$('sv-fold-enable'),getView:()=>mounted.get('rtl'),request:fetch,session:()=>snapshot.session,
  jump:line=>{const view=mounted.get('rtl');if(view)load('rtl',view.art,view.inputActive,line)}})
$('rtl').addEventListener('sv-fold-changed',()=>{
  edgeWindowRows.invalidate(mounted.get('rtl'))
  remoteEdgeKey=''
  queueRemoteEdges()
})
const searchArtifacts=createArtifactCatalog(()=>snapshot.records)
$('interaction-preview-open').hidden=!snapshot.interactionPreview
const ensureInteractionPreview=createLazyFeature(async()=>{
  const {setupInteractionPreview}=await import('../features/operation-combination/interaction-preview.mjs')
  return setupInteractionPreview($('interaction-preview-open'),{request:fetch,snapshot,artifactCatalog:searchArtifacts,
    openPattern:(id,requirementId)=>openCatalogItem(id,{requirementId}),
    openPatternFromCase:async origin=>(await ensurePatternWorkbench()).openFromCase(origin)})
})
bindLazyButton($('interaction-preview-open'),ensureInteractionPreview,error=>{$('notice').textContent=error.message})
const inventoryButton=document.createElement('button')
inventoryButton.id='source-inventory-open'
const planButton=document.createElement('button')
planButton.id='verification-plan-open'
planButton.textContent='検証計画'
$('verification-commands').append(planButton)
const verificationSourceButton=document.createElement('button')
verificationSourceButton.id='verification-sources-open'
verificationSourceButton.textContent='検証実装の根拠'
$('verification-commands').append(verificationSourceButton)
bindLazyButton(verificationSourceButton,async()=>{
  const {setupVerificationSources}=await import('../features/verification-plan/verification-sources.mjs')
  setupVerificationSources(verificationSourceButton,{request:fetch,snapshot,files,getSelection:()=>({patternId:selectedPattern,checkpointId:selectedCheckpoint})})
},error=>{$('notice').textContent=error.message})
bindLazyButton(planButton,async()=>{
  const {setupVerificationPlan}=await import('../features/verification-plan/verification-plan.mjs')
  setupVerificationPlan(planButton,{request:fetch,snapshot,openPattern:async(req,id)=>{
    try{
      if(await openCatalogItem(req))await selectCatalogPattern(id,req)
    }catch(error){$('notice').textContent=error.message}
  },openRequirement:async id=>{
    try{
      await openCatalogItem(id)
    }catch(error){$('notice').textContent=error.message}
  }})
})
inventoryButton.textContent='原文棚卸し'
$('decision-preview-open').before(inventoryButton)
const ingestButton=document.createElement('button')
ingestButton.id='specification-inventory-open'
ingestButton.textContent='仕様書取り込み台帳'
inventoryButton.before(ingestButton)
const coverageButton=document.createElement('button')
coverageButton.id='source-coverage-open'
coverageButton.textContent='原文カバレッジ'
ingestButton.before(coverageButton)
const sourceIdentityButton=document.createElement('button')
sourceIdentityButton.id='source-identity-open'
sourceIdentityButton.textContent='原文版間対応'
$('diff-open').after(sourceIdentityButton)
const perspectiveButton=document.createElement('button')
perspectiveButton.id='source-perspective-open'
perspectiveButton.textContent='抽出観点'
coverageButton.before(perspectiveButton)
const ipPerspectiveButton=document.createElement('button')
ipPerspectiveButton.textContent='IP別観点'
ipPerspectiveButton.id='ip-perspective-open'
perspectiveButton.before(ipPerspectiveButton)
const atomicButton=document.createElement('button')
atomicButton.textContent='原子要求レビュー'
atomicButton.id='atomic-review-open'
ipPerspectiveButton.before(atomicButton)
const originButton=document.createElement('button')
originButton.textContent='要求出自'
atomicButton.before(originButton)
const plannerButton=document.createElement('button')
plannerButton.textContent='AIタスク計画'
plannerButton.id='ai-planner-open'
originButton.before(plannerButton)
const dashboardButton=document.createElement('button')
dashboardButton.textContent='網羅性ダッシュボード'
dashboardButton.id='coverage-dashboard-open'
plannerButton.before(dashboardButton)
const releaseWorkbenchButton=document.createElement('button')
releaseWorkbenchButton.textContent='GUI 受入・移行'
dashboardButton.before(releaseWorkbenchButton)
bindLazyButton(releaseWorkbenchButton,async()=>{
  const {setupGuiReleaseWorkbench}=await import('../services/gui-release-workbench.mjs')
  setupGuiReleaseWorkbench(releaseWorkbenchButton,{request:fetch,snapshot})
},error=>{$('notice').textContent=error.message})
const sourceMapButton=document.createElement('button')
sourceMapButton.textContent='原文 Coverage Map'
sourceMapButton.id='source-map-open'
dashboardButton.before(sourceMapButton)
const humanReviewButton=document.createElement('button')
humanReviewButton.textContent='人間レビュー'
humanReviewButton.id='human-review-open'
sourceMapButton.before(humanReviewButton)
bindLazyButton(humanReviewButton,async()=>{
  const {setupHumanReview}=await import('../services/human-review.mjs')
  setupHumanReview(humanReviewButton,{request:fetch,snapshot,resolveEvidence:async ref=>{
    let anchor=db.get(ref)
    if(!anchor&&snapshot.lazyAnchors&&/^[A-Z][A-Z0-9_-]*$/.test(ref)){
      const response=await fetch('/api/browse/'+snapshot.snapshotId+'/anchor/'+encodeURIComponent(ref))
      if(response.ok){anchor=await response.json();db.set(ref,anchor)}
    }
    if(anchor?.kind==='Anchor'&&anchor.valid&&anchor.snapshot?.span)
      return {artifact:anchor.artifact,hash:filesById.get(anchor.artifact)?.hash,
        span:anchor.snapshot.span,search:true,relatedIds:[ref]}
    const file=files.find(f=>f.id===ref||f.path===ref)
    return file?{artifact:file.id,search:true}:null
  },jumpEvidence:detail=>window.dispatchEvent(new CustomEvent('sael:source-jump',{detail}))})
},error=>{$('notice').textContent=error.message})
bindLazyButton(sourceMapButton,async()=>{
  const {setupSourceMap}=await import('../services/source-map.mjs')
  setupSourceMap(sourceMapButton,{request:fetch,snapshot})
},error=>{$('notice').textContent=error.message})
bindLazyButton(dashboardButton,async()=>{
  const {setupCoverageDashboard}=await import('../services/coverage-dashboard.mjs')
  setupCoverageDashboard(dashboardButton,{request:fetch,snapshot,openPattern:(id,requirementId)=>openCatalogItem(id,{requirementId}),openRequirement:async id=>{
    try{
      await openCatalogItem(id)
    }catch(error){$('notice').textContent=error.message}
  }})
},error=>{$('notice').textContent=error.message})
bindLazyButton(plannerButton,async()=>{
  const {setupPlannerWorkbench}=await import('../services/planner-workbench.mjs')
  setupPlannerWorkbench(plannerButton,{request:fetch,snapshot})
},error=>{$('notice').textContent=error.message})
bindLazyButton(originButton,async()=>{
  const {setupOriginWorkbench}=await import('../services/origin-workbench.mjs')
  setupOriginWorkbench(originButton,{request:fetch,snapshot})
},error=>{$('notice').textContent=error.message})
bindLazyButton(atomicButton,async()=>{
  const {setupAtomicWorkbench}=await import('../services/atomic-workbench.mjs')
  setupAtomicWorkbench(atomicButton,{request:fetch,snapshot})
},error=>{$('notice').textContent=error.message})
bindLazyButton(ipPerspectiveButton,async()=>{
  const {setupIpPerspectiveView}=await import('../services/ip-perspective-view.mjs')
  setupIpPerspectiveView(ipPerspectiveButton,{request:fetch,snapshot,
    onComparison:(left,right)=>selectionContext.compare(left,right),clearComparison:()=>selectionContext.clearComparison()})
},error=>{$('notice').textContent=error.message})
bindLazyButton(perspectiveButton,async()=>{
  const {setupPerspectiveView}=await import('../services/perspective-view.mjs')
  setupPerspectiveView(perspectiveButton,{request:fetch,snapshot})
},error=>{$('notice').textContent=error.message})
bindLazyButton(coverageButton,async()=>{
  const {setupSourceCoverage}=await import('../services/source-coverage-view.mjs')
  setupSourceCoverage(coverageButton,{request:fetch,snapshot})
},error=>{$('notice').textContent=error.message})
bindLazyButton(sourceIdentityButton,async()=>{
  const {setupSourceIdentity}=await import('../services/source-identity-view.mjs')
  setupSourceIdentity(sourceIdentityButton,{request:fetch,snapshot})
},error=>{$('notice').textContent=error.message})
bindLazyButton(ingestButton,async()=>{
  const {setupInventoryLedger}=await import('../services/inventory-ledger.mjs')
  setupInventoryLedger(ingestButton,{request:fetch,snapshot})
},error=>{$('notice').textContent=error.message})
inventoryButton.hidden=!files.some(file=>file.artifactKind==='spec')
bindLazyButton(inventoryButton,async()=>{
  const {setupSourceInventory}=await import('../services/source-inventory.mjs')
  setupSourceInventory(inventoryButton,{request:fetch,snapshot,files})
})
const arbitrationButton=document.createElement('button')
arbitrationButton.textContent='Arbitration契約'
arbitrationButton.hidden=!files.some(file=>file.artifactKind==='spec')
inventoryButton.after(arbitrationButton)
bindLazyButton(arbitrationButton,async()=>{
  const {setupArbitrationContract}=await import('../features/contracts/arbitration-contract.mjs')
  setupArbitrationContract(arbitrationButton,{request:fetch,snapshot,onAnchor:id=>
    window.dispatchEvent(new CustomEvent('sael:anchor-jump',{detail:{id}}))})
})
const designDecisionsButton=document.createElement('button')
designDecisionsButton.textContent='設計判断'
arbitrationButton.after(designDecisionsButton)
bindLazyButton(designDecisionsButton,async()=>{
  const {setupDesignDecisions}=await import('../features/contracts/design-decision.mjs')
  setupDesignDecisions(designDecisionsButton,{request:fetch,snapshot,jump:openAnalysisAnchor,files})
},error=>{$('notice').textContent=error.message})
const validityButton=document.createElement('button')
validityButton.textContent='信号有効条件'
designDecisionsButton.after(validityButton)
bindLazyButton(validityButton,async()=>{
  const {setupSignalValidity}=await import('../features/contracts/signal-validity.mjs')
  setupSignalValidity(validityButton,{request:fetch,snapshot,jump:(artifact,line)=>{
    window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact,
      span:{startLine:line,endLine:line,startColumn:1,endColumn:1},search:true,relatedIds:[]}}))
  }})
})
const ownershipButton=document.createElement('button')
ownershipButton.textContent='資源所有権'
validityButton.after(ownershipButton)
bindLazyButton(ownershipButton,async()=>{
  const {setupOwnership}=await import('../features/contracts/resource-ownership.mjs')
  setupOwnership(ownershipButton,{request:fetch,snapshot})
})
const lifecycleButton=document.createElement('button')
lifecycleButton.textContent='Transaction 履歴'
ownershipButton.after(lifecycleButton)
bindLazyButton(lifecycleButton,async()=>{
  const {setupLifecycle}=await import('../features/contracts/transaction-lifecycle.mjs')
  setupLifecycle(lifecycleButton,{request:fetch,snapshot})
})
const pressureButton=document.createElement('button')
pressureButton.textContent='背圧経路'
lifecycleButton.after(pressureButton)
bindLazyButton(pressureButton,async()=>{
  const {setupPressure}=await import('../features/contracts/backpressure.mjs')
  setupPressure(pressureButton,{request:fetch,snapshot})
})
const mappingButton=document.createElement('button')
mappingButton.textContent='ビット対応'
pressureButton.after(mappingButton)
bindLazyButton(mappingButton,async()=>{
  const {setupMapping}=await import('../features/contracts/bit-mapping.mjs')
  setupMapping(mappingButton,{request:fetch,snapshot})
})
const ipCompatButton=document.createElement('button')
ipCompatButton.textContent='IP互換性'
mappingButton.after(ipCompatButton)
bindLazyButton(ipCompatButton,async()=>{
  const {setupIpCompatibility}=await import('../features/contracts/ip-compatibility.mjs')
  setupIpCompatibility(ipCompatButton,{request:fetch,snapshot})
})
const physicalButton=document.createElement('button')
physicalButton.textContent='物理測定照合'
ipCompatButton.after(physicalButton)
bindLazyButton(physicalButton,async()=>{
  const {setupPhysical}=await import('../features/contracts/physical-consistency.mjs')
  setupPhysical(physicalButton,{request:fetch,snapshot})
})
const ecoButton=document.createElement('button')
ecoButton.id='eco-review-open'
ecoButton.textContent='ECO再検証'
physicalButton.after(ecoButton)
bindLazyButton(ecoButton,async()=>{
  const {setupEcoReview}=await import('../features/contracts/eco-review.mjs')
  setupEcoReview(ecoButton,{request:fetch,snapshot})
})
const perfCompareButton=document.createElement('button')
perfCompareButton.textContent='性能比較'
ecoButton.after(perfCompareButton)
bindLazyButton(perfCompareButton,async()=>{
  const {setupPerformanceCompare}=await import('../features/contracts/performance-compare.mjs')
  setupPerformanceCompare(perfCompareButton,{request:fetch,snapshot})
})
const defectButton=document.createElement('button')
defectButton.textContent='不具合回帰'
perfCompareButton.after(defectButton)
bindLazyButton(defectButton,async()=>{
  const {setupDefectRegression}=await import('../features/contracts/defect-regression.mjs')
  setupDefectRegression(defectButton,{request:fetch,snapshot})
})
const engineeringButton=document.createElement('button')
engineeringButton.textContent='設計解析候補'
defectButton.after(engineeringButton)
bindLazyButton(engineeringButton,async()=>{
  const {setupEngineeringPreview}=await import('../features/contracts/engineering-preview.mjs')
  setupEngineeringPreview(engineeringButton,{request:fetch,snapshot})
})
const dftButton=document.createElement('button')
dftButton.textContent='DFT契約'
engineeringButton.after(dftButton)
bindLazyButton(dftButton,async()=>{
  const {setupDftContract}=await import('../features/contracts/dft-contract.mjs')
  setupDftContract(dftButton,{request:fetch,snapshot})
})
const patternVerdictButton=document.createElement('button')
patternVerdictButton.textContent='検証パタン判定'
dftButton.after(patternVerdictButton)
bindLazyButton(patternVerdictButton,async()=>{
  const {setupPatternVerdict}=await import('../features/verification-plan/verification-pattern-detail.mjs')
  setupPatternVerdict(patternVerdictButton,{request:fetch,snapshot,jump:openAnalysisAnchor})
})
const referenceScoreboardButton=document.createElement('button')
referenceScoreboardButton.textContent='参照モデル独立性'
patternVerdictButton.after(referenceScoreboardButton)
bindLazyButton(referenceScoreboardButton,async()=>{
  const {setupReferenceScoreboard}=await import('../features/verification-plan/reference-scoreboard.mjs')
  setupReferenceScoreboard(referenceScoreboardButton,{request:fetch,snapshot,openAnchor:openAnalysisAnchor})
})
const formalVerificationButton=document.createElement('button')
formalVerificationButton.textContent='形式検証'
referenceScoreboardButton.after(formalVerificationButton)
bindLazyButton(formalVerificationButton,async()=>{
  const {setupFormalVerification}=await import('../features/verification-plan/formal-verification.mjs')
  setupFormalVerification(formalVerificationButton,{request:fetch,snapshot})
},error=>{$('notice').textContent=error.message})
const regressionManagementButton=document.createElement('button')
regressionManagementButton.id='regression-management-open'
regressionManagementButton.textContent='回帰管理'
formalVerificationButton.after(regressionManagementButton)
bindLazyButton(regressionManagementButton,async()=>{
  const {setupRegressionManagement}=await import('../features/verification-plan/regression-management.mjs')
  setupRegressionManagement(regressionManagementButton,{request:fetch,snapshot,
    currentSnapshot:()=>accessRevoked?null:document.documentElement.dataset.snapshotId||snapshot.snapshotId,
    openArtifact:async(kind,ref,valid)=>{
      const matches=files.filter(f=>f.id===ref||f.path===ref)
      if(matches.length!==1||matches[0].stale||!valid())return false
      const file=matches[0]
      if(kind==='wave'&&/\.vcd$/i.test(file.path)){
        const viewer=await ensureWaveform()
        return valid()&&viewer?.openFile(file.id)
      }
      if(kind!=='log'||file.artifactKind!=='log'||!file.lines)return false
      artifactTabs.openFile(file.id,1)
      return true
    },
    openEvidence:(host,pattern,checkpoint)=>loadCompareEvidence(host,pattern,checkpoint,0,false,true)})
},error=>{$('notice').textContent=error.message})
const signoffButton=document.createElement('button')
signoffButton.textContent='検証 Sign-off'
regressionManagementButton.after(signoffButton)
bindLazyButton(signoffButton,async()=>{
  const {setupVerificationSignoff}=await import('../features/verification-plan/verification-signoff.mjs')
  setupVerificationSignoff(signoffButton,{request:fetch,snapshot,jump:openAnalysisAnchor})
},error=>{$('notice').textContent=error.message})
const patternWorkbenchButton=document.createElement('button')
patternWorkbenchButton.textContent='検証パタン作成'
signoffButton.after(patternWorkbenchButton)
const ensurePatternWorkbench=createLazyFeature(async()=>{
  const {setupPatternWorkbench}=await import('../features/verification-plan/pattern-editor.mjs')
  return setupPatternWorkbench(patternWorkbenchButton,{records,profileId:snapshot.profileId,sessionId:snapshot.session,snapshotId:snapshot.snapshotId,
    currentContext:()=>({snapshotId:snapshot.snapshotId,profileId:snapshot.profileId}),onAnchor:id=>
    window.dispatchEvent(new CustomEvent('sael:anchor-jump',{detail:{id}})),
    onCase:async id=>{
      try{(await ensureInteractionPreview()).openCase(id)}
      catch(error){$('notice').textContent=error.message}
    }})
})
bindLazyButton(patternWorkbenchButton,ensurePatternWorkbench,error=>{$('notice').textContent=error.message})
const specEditorButton=document.createElement('button')
specEditorButton.textContent='仕様書作成エディタ'
patternWorkbenchButton.after(specEditorButton)
const reviewCommentsButton=document.createElement('button')
reviewCommentsButton.id='review-thread-toggle'
reviewCommentsButton.textContent='レビューコメント'
specEditorButton.after(reviewCommentsButton)
let reviewCommentsView=null
const ensureReviewComments=createLazyFeature(async()=>{
  const {setupReviewComments}=await import('../features/gap-review/review-comments.mjs')
  reviewCommentsView=setupReviewComments(reviewCommentsButton,{request:fetch,snapshot,
    getSelection:()=>{
      const anchors=(current?.sourceAnchors||[]).map(id=>db.get(id)).filter(a=>a?.kind==='Anchor'&&a.valid)
      const jumped=db.get(lastJump?.id)
      const anchor=(jumped?.kind==='Anchor'&&jumped.valid?jumped:null)||anchors[0]
      const related=anchor&&anchors.some(a=>a.id===anchor.id)
      return {anchorRefs:anchor?[anchor.id]:[],targetRefs:related&&current?.id?[current.id]:[]}
    },
    openTarget:id=>void openCatalogItem(id),
    openAnchor:(id,revision)=>{
      if(revision!==snapshot.snapshotId){$('notice').textContent='旧版のアンカーです。';return}
      void openAnalysisAnchor(id)
    }})
})
bindLazyButton(reviewCommentsButton,ensureReviewComments,error=>{$('notice').textContent=error.message})
window.addEventListener('sael:requirement-change',()=>reviewCommentsView?.refresh())
window.addEventListener('sael:anchor-selection-change',()=>reviewCommentsView?.refresh())
const aiGenerationButton=document.createElement('button')
aiGenerationButton.id='ai-generation-toggle'
aiGenerationButton.textContent='AI検証項目'
reviewCommentsButton.after(aiGenerationButton)
bindLazyButton(aiGenerationButton,async()=>{
  const {setupGenerationWorkbench}=await import('../features/verification-plan/ai-verification-generation.mjs')
  setupGenerationWorkbench(aiGenerationButton,{snapshot:()=>snapshot,getRequirement:()=>current?.id,
    openAnchor:id=>void openAnalysisAnchor(id),request:fetch})
},error=>{$('notice').textContent=error.message})
const equivalenceButton=document.createElement('button')
equivalenceButton.id='verification-equivalence-toggle'
equivalenceButton.textContent='検証パタン同値判定'
aiGenerationButton.after(equivalenceButton)
bindLazyButton(equivalenceButton,async()=>{
  const {setupEquivalenceWorkbench}=await import('../features/verification-plan/pattern-comparison.mjs')
  setupEquivalenceWorkbench(equivalenceButton,{snapshot:()=>snapshot,request:fetch,
    openAnchor:id=>void openAnalysisAnchor(id)})
},error=>{$('notice').textContent=error.message})
bindLazyButton(specEditorButton,async()=>{
  const {createSpecEditorDetail}=await import('../features/spec-rtl/spec-editor-setup.mjs')
  const {createSessionSpecDrafts}=await import('../features/spec-rtl/spec-editor.mjs')
  const drafts=getSessionSpecDrafts(createSessionSpecDrafts)
  const picker=document.createElement('dialog');picker.className='decision-preview'
  picker.innerHTML='<header><strong>仕様原文を選択</strong><button data-close>閉じる</button></header><label>検索 <input type="search" data-search maxlength="128"></label><label><input type="checkbox" data-retained> 保持Draftのみ</label><select data-file aria-label="仕様原文"></select><nav><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav><button data-open>編集を開始</button><p role="status"></p>'
  const select=picker.querySelector('select')
  const catalog=new Map(files.filter(f=>f.artifactKind==='spec').map(f=>[f.id,f.path]))
  let page=0,searchTimer=0,opening=null
  function refreshPicker(){
    const previous=select.value,retained=new Map(drafts.list().map(d=>[d.artifactId,d]))
    const query=picker.querySelector('[data-search]').value.trim().toLocaleLowerCase()
    const only=picker.querySelector('[data-retained]').checked
    const candidates=only?[...retained.keys()].map(id=>[id,catalog.get(id)||id]):[...catalog]
    const matches=query?candidates.filter(([id,path])=>(id+' '+path).toLocaleLowerCase().includes(query)):candidates
    const pages=Math.max(1,Math.ceil(matches.length/100));page=Math.min(page,pages-1)
    select.replaceChildren()
    for(const [id,path] of matches.slice(page*100,(page+1)*100)){
      const draft=retained.get(id)
      const o=document.createElement('option');o.value=id
      o.textContent=path+(draft?' · 保持Draft '+draft.operationCount+' 操作':'');select.append(o)
    }
    if([...select.options].some(o=>o.value===previous))select.value=previous
    picker.querySelector('[data-page]').textContent=(page+1)+' / '+pages+' · '+matches.length+' 件'
    picker.querySelector('[data-prev]').disabled=page===0
    picker.querySelector('[data-next]').disabled=page+1>=pages
    picker.querySelector('[data-open]').disabled=!select.options.length
    picker.querySelector('[role=status]').textContent=select.options.length?'':
      only&&!retained.size?'保持したDraftはありません。':'一致する仕様原文がありません。'
  }
  picker.querySelector('[data-retained]').onchange=()=>{page=0;refreshPicker()}
  picker.querySelector('[data-search]').oninput=()=>{
    picker.querySelector('[data-open]').disabled=true
    clearTimeout(searchTimer);searchTimer=setTimeout(()=>{searchTimer=0;page=0;refreshPicker()},120)
  }
  picker.querySelector('[data-prev]').onclick=()=>{if(page){page--;refreshPicker()}}
  picker.querySelector('[data-next]').onclick=()=>{page++;refreshPicker()}
  refreshPicker()
  document.body.append(picker)
  picker.querySelector('[data-close]').onclick=()=>picker.close()
  picker.onclose=()=>{clearTimeout(searchTimer);searchTimer=0;opening?.abort();opening=null;picker.remove()}
  picker.querySelector('[data-open]').onclick=async()=>{
    opening?.abort()
    const controller=opening=new AbortController(),artifactId=select.value
    picker.querySelector('[data-open]').disabled=true
    try{
      const detail=await createSpecEditorDetail({snapshot,artifactId,signal:controller.signal,
        request:fetch,edit:true,
        currentSnapshot:()=>document.documentElement.dataset.snapshotId||snapshot.snapshotId,
        currentProfile:()=>snapshot.profileId})
      const candidate=filesById.get(mounted.get('rtl')?.art)
      const rtl=candidate?.artifactKind==='rtl'?candidate:null
      if(rtl){
        try{
          const result=await sourceRows.read('/api/lines/'+rtl.id+'/'+rtl.hash+'/1')
          detail.rightText=rtl.path+' · 先頭範囲\n'+(result?.rows||[]).join('\n')
        }catch{detail.rightText='RTL 原文を取得できません。'}
      }
      if(controller.signal.aborted||!picker.open||accessRevoked)return
      picker.close()
      window.dispatchEvent(new CustomEvent('sael:open-spec-editor',{detail}))
    }catch(error){if(!controller.signal.aborted)picker.querySelector('[role=status]').textContent=error.message}
    finally{
      if(opening===controller){opening=null;picker.querySelector('[data-open]').disabled=!select.options.length}
    }
  }
  specEditorButton.onclick=()=>{if(!picker.isConnected)document.body.append(picker);refreshPicker();picker.showModal()}
},error=>{$('notice').textContent=error.message})
$('decision-preview-open').hidden=!snapshot.decisionPreview
bindLazyButton($('decision-preview-open'),async()=>{
  const {setupDecisionPreview}=await import('../features/decision-table/decision-preview.mjs')
  setupDecisionPreview($('decision-preview-open'),{request:(...args)=>fetch(...args),snapshot,
    openPattern:(id,requirementId,checkpointId,conditionSelection)=>openCatalogItem(id,{requirementId,checkpointId,conditionSelection})})
},error=>{$('notice').textContent=error.message})
bindLazyButton($('sv-outline-open'),async()=>{
  const {setupSvOutline}=await import('../rendering/sv-outline.mjs')
  setupSvOutline($('sv-outline-open'),{
    getView:()=>rightKind==='rtl'&&!mounted.get('rtl')?.archiveFile?mounted.get('rtl'):null,
    jump:line=>{
      const view=mounted.get('rtl')
      if(view&&rightKind==='rtl')load('rtl',view.art,view.inputActive,line)
    },
    request:fetch,session:()=>snapshot.session
  })
},error=>{$('notice').textContent=error.message})
bindLazyButton($('code-minimap-toggle'),async()=>{
  const {setupCodeMinimap}=await import('../rendering/code-minimap.mjs')
  setupCodeMinimap($('code-minimap-toggle'),()=>rightKind==='rtl'?mounted.get('rtl'):null,(view,line)=>load('rtl',view.art,view.inputActive,line,false,null,view.archiveFile),()=>snapshot.session,view=>{
    const owner=remoteRangeOwners.get(view.inputActive)
    if(!owner||!/^(?:(?:ia|ip):)?[A-Z][A-Z0-9_-]*$/.test(owner))return null
    const state=owner.startsWith('ia:')?'approved':owner.startsWith('ip:')?'proposed':'all'
    const rid=owner.replace(/^(?:ia|ip):/,'')
    return browse+'impact-overview/'+rid+'?'+new URLSearchParams({artifact:view.file.id,hash:view.file.hash,state})
  })
},error=>{$('notice').textContent=error.message})
const detachedWindows=new Map()
let searchHighlight=null
function clearSearchHighlight(){
  if(!searchHighlight)return
  for(const [id,view] of mounted)if(view.art===searchHighlight.artifact)mounted.delete(id)
  searchHighlight=null
}
// Repeated comparisons revisit distinct windows. Keep source text in memory
// within a byte budget so those revisits avoid another HTTP read.
const pages=createSourcePageCache({maxPages:64,maxBytes:8*1024*1024}), requests=new Map(), positions=new Map(), epochs=new Map()
// implementation() returns a stable active-range array from the impact LRU.
// Reuse its per-file filter and high-fanout interval index across selections;
// WeakMap keeps old graph revisions collectible when their cache entries age out.
const rangeRenderCache=new WeakMap()
const rangeArtifactGroups=createArtifactGroups()
let renderMetrics=false, metricSelectionEpoch=0
async function enableRenderMetrics(initialStartup){
  const {setupRenderMetrics}=await import('../rendering/render-metrics.mjs')
  if(renderMetrics)return
  setupRenderMetrics(snapshot,{initialStartup,onStop:()=>{
    renderMetrics=false
    showMetricsEnable()
  }})
  renderMetrics=true
}
function showMetricsEnable(){
  const enable=document.createElement('button')
  enable.textContent='描画計測を有効化'
  document.querySelector('footer').append(enable)
  enable.onclick=async()=>{
    enable.disabled=true
    try{await enableRenderMetrics(false);enable.remove()}
    catch(error){enable.disabled=false;$('notice').textContent='描画計測を開始できませんでした。'}
  }
}
if(new URLSearchParams(location.search).get('metrics')==='1')await enableRenderMetrics(true)
else showMetricsEnable()
const highlightJobs=createHighlightJobs(()=>new Worker('/workers/highlight-worker.js',{type:'module'}))
const sourceLoadTickets=new Map()
const paneCenterEpochs=new Map()
const cancelHighlight=pane=>highlightJobs.cancel(pane)
const prepareHighlight=(...args)=>highlightJobs.run(...args)
window.addEventListener('pagehide',()=>highlightJobs.close())
const sourceMaps=new Map()
const pendingSourceMaps=new Map()
function warmSourceMap(artifact,first,count){
  if(!snapshot.lazyAnchors)return
  const key=artifact+'/'+first+'/'+count
  if(sourceMaps.has(key)||pendingSourceMaps.has(key)||pendingSourceMaps.size>=3)return
  const query=new URLSearchParams({artifact,first:String(first),last:String(first+count-1)})
  const task=fetch(browse+'source-map?'+query).then(response=>{
    if(!response.ok)throw Error('source map')
    return response.json()
  }).then(lines=>{
    const mapped=new Set(lines)
    if(sourceMaps.size>=128)sourceMaps.delete(sourceMaps.keys().next().value)
    sourceMaps.set(key,mapped)
    return mapped
  }).finally(()=>pendingSourceMaps.delete(key))
  pendingSourceMaps.set(key,task)
  task.catch(()=>{})
}
const fenceContexts=new Map()
const pendingFenceContexts=new Map()
function warmFenceContext(file,first){
  if(!formattedMarkdown||file.artifactKind!=='spec'||first<=1)return
  const key=file.id+'/'+file.hash+'/'+first
  if(fenceContexts.has(key)||pendingFenceContexts.has(key)||pendingFenceContexts.size>=3)return
  const query=new URLSearchParams({artifact:file.id,hash:file.hash,first:String(first),blocks:'1',math:'1'})
  const task=fetch('/api/v1/markdown-context?'+query,{headers:{'X-SAEL-Session':snapshot.session||''}})
    .then(response=>{if(!response.ok)throw Error('Markdown context');return response.json()})
    .then(state=>{
      if(fenceContexts.size>=128&&!fenceContexts.has(key))fenceContexts.delete(fenceContexts.keys().next().value)
      fenceContexts.set(key,state)
      return state
    }).finally(()=>pendingFenceContexts.delete(key))
  pendingFenceContexts.set(key,task)
  task.catch(()=>{})
}
const prefetchedRangeData=createDisplaySpanCache()
// Share in-flight range responses between scroll prefetch and foreground jumps.
const displaySpanReads=createSourceRowLoader({has:()=>false},async(url,signal)=>
  readDisplaySpans(await fetch(url,{signal})))
const svContextCache=createSvContextCache(async(file,first,signal)=>{
  const query=new URLSearchParams({artifact:file.id,hash:file.hash,first:String(first)})
  const response=await fetch('/api/v1/sv-context?'+query,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
  if(!response.ok)throw Error('コードの構文表示に必要な前後状態を取得できません。')
  return response.json()
})
async function fetchSourceRows(url,signal){
  const early=startupReads.get(url)
  if(early){
    const result=await waitForShared(early,signal)
    startupReads.delete(url)
    if(result)return result
  }
  const response=await fetch(url,{signal})
  if(response.status===422)return {status:422,rows:[]}
  if(!response.ok)throw Error(response.status)
  return {status:response.status,rows:await response.json()}
}
const sourceRows=createSourceRowLoader(pages,fetchSourceRows,{onTiming:({phase,outcome,background,ms})=>{
  if(renderMetrics)window.dispatchEvent(new CustomEvent('sael:render-phase',{
    detail:{phase:'source-'+phase+'-'+(background?'prefetch':'foreground')+'-'+outcome,ms}}))
}})
const sourcePreviews=createSourcePreviewLoader(async(url,signal)=>{
  const response=await fetch(url,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
  if(!response.ok)throw Error(response.status)
  return response.json()
})
const centerPane=createPaneCenterQueue()
// Keep one bounded set of recently visited windows per pane for Follow revisits.
const newDetachedWindowCache=()=>createDetachedWindowCache({maxEntries:32,maxBytes:4*1024*1024})
function rememberDetachedWindow(id,prior,pane){
  if(!prior?.windowKey||prior.syntaxAnalysis?.pending||!pane.contains(prior.node))return
  let cache=detachedWindows.get(id)
  if(!cache){cache=newDetachedWindowCache();detachedWindows.set(id,cache)}
  cache.set(prior.windowKey,Array.from(pane.childNodes),prior.rows,prior.syntaxAnalysis?.tokens,prior)
}
const sourceLoadQueue=createSourceLoadQueue()
function cancelSourceLoad(id){
  sourceLoadQueue.forget(id)
  sourceLoadTickets.set(id,(sourceLoadTickets.get(id)||0)+1)
  requests.get(id)?.abort()
}
function load(id,art,active,requested,preserveScroll=false,windowMove=null,archiveFile=null){
  const reusable=requested==null&&!windowMove&&!requests.get(id)?.signal.aborted
  const key=[art,active,preserveScroll,archiveFile,current?.id,currentSourcePage(),formattedMarkdown,
    rightKind,rtlPrimaryAnchor?.id]
  return sourceLoadQueue.run(id,key,
    ()=>loadSource(id,art,active,requested,preserveScroll,windowMove,archiveFile),reusable)
}
async function loadSource(id,art,active,requested,preserveScroll=false,windowMove=null,archiveFile=null){
  const centerEpoch=paneCenterEpochs.get(id)||0
  const page=currentSourcePage()
  const started=renderMetrics?performance.now():0
  const metricSelection=renderMetrics?current?.id:null
  const metricEpoch=metricSelectionEpoch
  const metricHydrated=renderMetrics&&(!snapshot.windowed||loaded.has(metricSelection))
  const loadTicket=(sourceLoadTickets.get(id)||0)+1
  sourceLoadTickets.set(id,loadTicket)
  rangeArtifactGroups.supersede(id,active)
  const notifyRendered=(first,linked)=>{
    if(renderMetrics)requestAnimationFrame(()=>requestAnimationFrame(()=>{
      if(current?.id===metricSelection&&sourceLoadTickets.get(id)===loadTicket){
        const painted=id==='rtl'&&linked&&hasVisibleSourcePaint(pane)
        window.dispatchEvent(new CustomEvent('sael:pane-rendered',{detail:{
          requirementId:metricSelection,pane:id,artifact:art,first,windowMove:!!windowMove,
          linked,hydrated:metricHydrated,painted
        }}))
        if(renderMetrics&&painted&&metricHydrated&&metricEpoch===metricSelectionEpoch)
          window.dispatchEvent(new CustomEvent('sael:selection-painted',{detail:{id:metricSelection,epoch:metricEpoch}}))
      }
    }))
  }
  const running=highlightJobs.get(id)
  if(running&&(running.owner!==active||running.artifact!==art))cancelHighlight(id)
  const file=archiveFile||db.get(art), pane=$(id)
  const primary=id==='rtl'&&rightKind==='rtl'&&!artifactTabs.current&&rtlPrimaryAnchor?.artifact===art?
    rtlPrimaryAnchor:null
  // Range grouping and highlighting may take several frames. Release the
  // previous network reads immediately while the new indexes are prepared.
  const previousRequest=requests.get(id)
  if(supersedesSourceRequest(previousRequest,art,active,primary?.id,requested,windowMove))
    previousRequest.abort()
  if(!file){
    requests.get(id)?.abort();mounted.delete(id);pane.textContent='対象ファイルなし'
    const name=pane.parentNode.querySelector('h2 small')
    if(name){name.textContent='対象ファイルなし';name.removeAttribute('title')}
    const identity=pane.parentNode.querySelector('[data-source-identity]')
    if(identity)identity.hidden=true
    return
  }
  const historyPosition=historySourcePositions.get(id)
  if(historyPosition?.art===art&&historyPosition.hash===file.hash&&historyPosition.line<=file.lines){
    requested=historyPosition.line
    preserveScroll=false
    windowMove={first:sourceWindowFirst(requested,file.lines,page),anchor:requested,
      offset:historyPosition.scroll[1],x:historyPosition.scroll[0]}
  }else if(historyPosition)historySourcePositions.delete(id)
  const modePosition=id==='rtl'&&modeResume?.art===art&&modeResume.hash===file.hash?modeResume:null
  if(!historyPosition&&modePosition&&modePosition.line<=file.lines){
    requested=modePosition.line
    windowMove={first:sourceWindowFirst(requested,file.lines,page),anchor:requested,
      offset:modePosition.offset,x:modePosition.x}
  }
  let resume=historyPosition?.art===art&&historyPosition.hash===file.hash?null:workGuide.peek(id,art,file.hash)
  const resumedView=mounted.get(id)
  if(resume&&resumedView&&requested!=null){workGuide.take(id,art,file.hash);resume=null}
  else if(resume&&resume.line<=file.lines&&(!resumedView||resumedView.inputActive!==active)){
    requested=resume.line
    windowMove={first:sourceWindowFirst(resume.line,file.lines,page),anchor:resume.line,
      offset:resume.offset,x:resume.x}
  }else resume=null
  const inputActive=active, remoteOwner=remoteRangeOwners.get(inputActive)
  let byArtifact=rangeRenderCache.get(active)
  if(!byArtifact){byArtifact=new Map();rangeRenderCache.set(active,byArtifact)}
  let renderedRanges=byArtifact.get(art)
  if(!renderedRanges){
    let ranges
    if(active.length>5000){
      let groups
      try{groups=await rangeArtifactGroups.read(id,active,loadTicket)}
      catch(error){if(error.name==='AbortError'||sourceLoadTickets.get(id)!==loadTicket)return;throw error}
      if(sourceLoadTickets.get(id)!==loadTicket)return
      ranges=groups.get(art)||[]
    }else ranges=active.filter(a=>a.artifact===art)
    // Build a compact index for selected anchors only. Querying the global
    // interval index per row can enumerate thousands of unrelated overlaps.
    let index=null
    if(ranges.length>5000){
      const pendingIndex=prepareHighlight(id,art,ranges,inputActive)
      renderedRanges={active:ranges,pending:pendingIndex}
      byArtifact.set(art,renderedRanges)
      try{index=await pendingIndex}
      catch(error){
        if(byArtifact.get(art)===renderedRanges)byArtifact.delete(art)
        if(error.name!=='AbortError'&&sourceLoadTickets.get(id)===loadTicket)pane.textContent=error.message
        return
      }
      renderedRanges.index=index
      delete renderedRanges.pending
    }else if(ranges.length>intervalIndexThreshold)index=buildHighlightIndex(art,ranges)
    if(!renderedRanges){
      renderedRanges={active:ranges,index}
      byArtifact.set(art,renderedRanges)
    }
  }
  if(renderedRanges.pending){
    try{await renderedRanges.pending}catch{return}
  }
  if(sourceLoadTickets.get(id)!==loadTicket)return
  active=renderedRanges.active
  let selectedIndex=renderedRanges.index
  const name=pane.parentNode.querySelector('h2 small')
  if(name){if(name.textContent!==file.path)name.textContent=file.path;name.title=file.path}
  if(name){
    let identity=pane.parentNode.querySelector('[data-source-identity]')
    if(!identity){
      identity=document.createElement('small')
      identity.dataset.sourceIdentity=''
      identity.className='source-identity'
      identity.tabIndex=0
      name.after(identity)
    }
    const revision=file.revision??'未記録'
    const label='rev '+revision+' · '+(file.hash||'').slice(0,8)
    const detail=file.path+' · revision '+revision+' · SHA-256 '+(file.hash||'未記録')+
      ' · snapshot '+snapshot.snapshotId+' · profile '+snapshot.profileId
    if(identity.textContent!==label)identity.textContent=label
    identity.title=detail
    identity.setAttribute('aria-label',detail)
    identity.hidden=false
  }
  const prior=mounted.get(id)
  // A followed anchor is a navigation target even when the caller did not
  // supply an explicit line. Protect its centering from scroll-driven window
  // slides while the new source is mounting.
  if(id==='rtl'&&primary&&!windowMove&&!preserveScroll&&requested==null&&
      (prior?.art!==art||prior?.primary?.id!==primary.id))requested=line(primary)
  const retainSlidingWindow=!!windowMove&&prior?.art===art&&prior.hash===file.hash&&pane.contains(prior.node)
  // A cached impact reuses the same file-local ranges. Unrelated UI updates
  // need no source fetch, set construction, HTML generation or scroll change.
  const pending=requests.get(id)
  // A render following an explicit jump must retain the target until its
  // centering frame has run, even if a hydration render supersedes the load.
  if(!windowMove&&requested==null&&pending?.jump&&pending.jumpArt===art&&pending.jumpOwner===current?.id)
    requested=pending.jumpLine
  if(!windowMove&&requested==null&&prior?.pageSize===page&&prior.art===art&&prior.hash===file.hash&&
    prior.formattedMarkdown===formattedMarkdown&&prior.inputActive===inputActive&&prior.primary?.id===primary?.id&&pane.contains(prior.node)&&
    (!pending?.loading||pending.renderActive===inputActive)){
    notifyRendered(prior.first,prior.active.length>0||!!prior.highlightIndex?.packed?.length)
    return
  }
  const epoch=(epochs.get(id)||0)+1
  epochs.set(id,epoch)
  const target=requested??(preserveScroll&&mounted.get(id)?.art===art?mounted.get(id).first:
    active.length?line(active[0]):positions.get(art)||1)
  const columnOwner=linkedColumnRequests.get(id)
  const columnInWindow=windowMove&&columnOwner&&columnOwner.line>=windowMove.first&&columnOwner.line<windowMove.first+page
  if(columnOwner&&(columnOwner.art!==art||columnOwner.hash!==file.hash||
    (windowMove?!columnInWindow:columnOwner.line!==target)||archiveFile)){
    columnOwner.controller.abort()
    linkedColumnRequests.delete(id)
    linkedColumnPanels.get(id).hidden=true
  }
  if(name&&file.documentSource){
    const key=snapshot.snapshotId+':'+art+':'+target
    name.dataset.documentLocation=key
    fetch('/api/document-location/'+snapshot.snapshotId+'/'+art+'?line='+target)
      .then(r=>r.ok?r.json():null).then(data=>{
        if(!data||name.dataset.documentLocation!==key)return
        const unit=data.location?.unit
        const label=unit?(data.format==='pdf'?' p.':' 段落 ')+unit:''
        name.textContent=file.path+' · '+data.path+label+' · 版 '+data.documentHash.slice(0,12)+
          (data.format==='pdf'?' · OCR未確認（未実施）':'')+(data.pageTextExtracted===false?' · 文字未取得（原PDFで確認）':'')+
          (data.stale?' · 要更新':'')+(unit?'':' · 位置未解決')
        if(!data.stale&&unit){
          const jumpable=data.format!=='pdf'||data.pageTextExtracted===true
          const original=document.createElement('a')
          original.href='/api/document-original/'+snapshot.snapshotId+'/'+art+
            (data.format==='pdf'&&jumpable?'#page='+unit:'')
          original.textContent=data.format==='pdf'?(jumpable?' · 原PDFを開く':' · 原PDFを開く（文字未取得のため位置へ移動しない）'):' · 原DOCXを取得'
          original.target='_blank';original.rel='noopener'
          name.append(original)
          if(data.format==='pdf'&&jumpable){
            const preview=document.createElement('button')
            preview.type='button';preview.textContent='原PDFを並べて表示'
            preview.onclick=()=>showOriginalPdf(snapshot.snapshotId,art,unit,data.path,data.unitCount,target,data.documentHash)
            name.append(preview)
          }
          if(data.format==='docx'){
            const preview=document.createElement('button')
            preview.type='button';preview.textContent='原DOCXの段落を並べて表示'
            preview.onclick=()=>showOriginalDocx(snapshot.snapshotId,art,unit,data.path,data.documentHash)
            name.append(preview)
          }
        }
        name.title=name.textContent
      }).catch(()=>{})
  }else if(name)delete name.dataset.documentLocation
  const savedScroll=preserveScroll&&prior?.art===art?[pane.scrollLeft,pane.scrollTop]:null
  const keep=!windowMove&&prior?.pageSize===page&&prior.art===art&&prior.hash===file.hash&&
    prior.formattedMarkdown===formattedMarkdown&&pane.contains(prior.node)&&
    target>=prior.first&&target<prior.first+prior.rows.length
  const first=windowMove?windowMove.first:keep?prior.first:sourceWindowFirst(target,file.lines,page)
  const detachedKey=detachedSourceKey(art,file.hash,first,inputActive,formattedMarkdown,
    searchHighlight,page,primary?.id,remoteOwner)
  // A previously rendered window already contains its verified source metadata
  // and syntax analysis. Avoid re-fetching context and rebuilding that analysis.
  const cachedView=!keep&&!windowMove&&detachedKey?detachedWindows.get(id)?.view(detachedKey):null
  positions.set(art,target)
  requests.get(id)?.abort()
  const controller=new AbortController()
  controller.renderActive=inputActive
  controller.renderArt=art
  controller.renderPrimary=primary?.id
  controller.jump=!windowMove&&requested!=null
  controller.jumpArt=art;controller.jumpLine=target;controller.jumpOwner=current?.id
  requests.set(id,controller)
  const expectedRows=Math.min(page,file.lines-first+1)
  // The lexical state depends on the file and first line, not on the source
  // response. Fetch it alongside rows and link metadata.
  const priorSyntax=prior?.art===art&&prior.hash===file.hash?prior.syntaxStates?.[first-prior.first]:null
  const measureTask=(phase,task)=>{
    if(!renderMetrics)return task
    const begin=performance.now()
    return task.finally(()=>window.dispatchEvent(new CustomEvent('sael:render-phase',{
      detail:{phase:id+'-'+phase,ms:performance.now()-begin}})))
  }
  const contextTask=!cachedView&&!['spec','log'].includes(file.artifactKind)&&!priorSyntax&&first>1&&
    !(keep&&prior.rows&&prior.syntaxAnalysis&&!prior.syntaxAnalysis.failed&&!prior.syntaxAnalysis.pending)?
    measureTask('lex-context',svContextCache.read(file,first,controller.signal))
      .then(value=>({value}),error=>({error})):null
  // Independent metadata requests share cancellation with the source request.
  const json=async(url,headers)=>{
    const response=await fetch(url,{signal:controller.signal,headers})
    if(!response.ok)throw Error('metadata')
    return response.json()
  }
  const remember=(cache,key,value,limit)=>{
    if(cache.size>=limit&&!cache.has(key))cache.delete(cache.keys().next().value)
    cache.set(key,value)
    return value
  }
  const mapTask=async()=>{
    if(archiveFile)return new Set()
    if(!snapshot.lazyAnchors)return null
    if(keep)return prior.mappedLines
    const key=art+'/'+first+'/'+expectedRows
    if(sourceMaps.has(key))return sourceMaps.get(key)
    let lines
    if(pendingSourceMaps.has(key)){
      try{lines=await waitForShared(pendingSourceMaps.get(key),controller.signal)}
      catch(error){if(controller.signal.aborted)throw error}
    }
    if(!lines){
      const coverage=sourceMapCoverage(sourceMaps,art,first,expectedRows)
      // Avoid many requests for a fragmented cache.
      const gaps=coverage.missing.length>3?[[first,first+expectedRows]]:coverage.missing
      lines=gaps.length===1&&gaps[0][0]===first&&gaps[0][1]===first+expectedRows?new Set():coverage.lines
      const pages=await Promise.all(gaps.map(([lo,hi])=>{
        const params=new URLSearchParams({artifact:art,first:String(lo),last:String(hi-1)})
        return json(browse+'source-map?'+params)
      }))
      for(const page of pages)for(const line of page)lines.add(line)
    }
    if(controller.signal.aborted)return null
    return remember(sourceMaps,key,lines,128)
  }
  const rangeTask=async()=>{
    if(!remoteOwner)return null
    const key=displayWindowKey(remoteOwner,art,first,first+expectedRows-1)
    if(remoteRangePages.has(key))return remoteRangePages.get(key)
    const query=new URLSearchParams({artifact:art,first:String(first),last:String(first+expectedRows-1),columns:'4096',format:'f64le',includeNext:'1'})
    const packed=prefetchedRangeData.get(key)??await displaySpanReads.read(rangeUrl(remoteOwner,query),controller.signal)
    prefetchedRangeData.delete(key)
    if(controller.signal.aborted)return null
    let items,index
    if(packed?.format==='span4'&&packed.spans?.length>5000*4){
      // The UI receives the merged paint index without expanding every wire
      // span into an anchor object on the main thread.
      index=await prepareHighlight(id,art,null,inputActive,packed)
      items=[]
    }else{
      items=unpackDisplaySpans(packed,art)
      index=items.length>intervalIndexThreshold?buildHighlightIndex(art,items):null
    }
    if(controller.signal.aborted)return null
    const result={active:items,index}
    remoteRangePages.set(key,result)
    return result
  }
  let fenced=keep?prior.fenced:cachedView?.fenced||null
  const fenceTask=async()=>{
    if(file.artifactKind!=='spec'||!formattedMarkdown||fenced||first<=1)return null
    const key=art+'/'+file.hash+'/'+first
    if(fenceContexts.has(key))return fenceContexts.get(key)
    if(pendingFenceContexts.has(key)){
      try{return await waitForShared(pendingFenceContexts.get(key),controller.signal)}
      catch(error){if(controller.signal.aborted)throw error}
    }
    const query=new URLSearchParams({artifact:art,hash:file.hash,first:String(first),blocks:'1',math:'1'})
    const state=await json('/api/v1/markdown-context?'+query,{'X-SAEL-Session':snapshot.session||''})
    if(controller.signal.aborted)return null
    return remember(fenceContexts,key,state,128)
  }
  let metadataSettled=false
  const metadataTask=(cachedView?Promise.resolve([cachedView.mappedLines,
    {active:cachedView.active,index:cachedView.highlightIndex},null]):Promise.all([
    measureTask('map',mapTask()),measureTask('ranges',rangeTask()),measureTask('fence',fenceTask())]))
    .then(value=>{metadataSettled=true;return {value}},error=>{metadataSettled=true;return {error}})
  // Only split small inline artifacts. Large sources must stay windowed even
  // when a caller supplied text in the snapshot payload.
  let rows=cachedView?cachedView.rows:keep?prior.rows:(file.text!==undefined&&file.lines<=page&&file.text.length<=65536&&
    !/[^\n]{4097}/.test(file.text)?file.text.split('\n'):undefined)
  let truncated=cachedView?cachedView.truncated:keep?prior.truncated:null
  if(!rows){
    const url='/api/lines/'+art+'/'+file.hash+'/'+first
    rows=pages.get(url)
    if(!rows){
      if(!savedScroll&&!retainSlidingWindow)pane.textContent='読み込み中…'
      controller.loading=true
      try{
        const result=await measureTask('source-read',sourceRows.read(url,controller.signal))
        rows=result?.rows||[]
        if(result?.status===422||!result||rows.some(text=>text.length>4096)){
          const query=new URLSearchParams({artifact:art,hash:file.hash,first:String(first)})
          const data=await sourcePreviews.read('/api/v1/source-preview?'+query,controller.signal)
          rows=data.rows;truncated=new Set(data.truncated)
        }
        if(controller.signal.aborted)return
        if(!truncated?.size){
          pages.set(url,rows)
        }
      }catch(error){
        if(!controller.signal.aborted){
          const message=error.message==='409'?'版が変わりました。再読み込みしてください。':'取得失敗。読込範囲の上限は 1 MiB です。'
          if(retainSlidingWindow)$('notice').textContent=message+' 現在の表示範囲を維持します。'
          else pane.textContent=message
        }
        controller.abort()
        return
      }finally{controller.loading=false}
    }
  }
  if(rows.length>page)rows=rows.slice(0,page)
  // Lexing needs rows and lexical context, but not link metadata. Start it
  // while the independent metadata requests are still in flight.
  let syntaxResult=null
  const syntaxTask=measureTask('syntax',(async()=>{
    if(cachedView)return cachedView.syntaxAnalysis
    if(['spec','log'].includes(file.artifactKind))return null
    if(keep&&prior.rows===rows&&prior.syntaxAnalysis&&!prior.syntaxAnalysis.failed&&!prior.syntaxAnalysis.pending)return prior.syntaxAnalysis
    let context=priorSyntax
    if(!context&&contextTask){
      const result=await contextTask
      if(result.error)throw result.error
      context=result.value
    }
    return prepareSyntaxForWindow(rows,context||{},controller.signal)
  })()).then(value=>({value}),error=>({error})).then(result=>(syntaxResult=result))
  // A table header may be the final row of this source window. Read the
  // following window only when its first row can establish a table.
  let markdownNextRow=''
  if(!keep&&!cachedView&&file.artifactKind==='spec'&&formattedMarkdown&&rows.length===page&&
    rows.at(-1)?.includes('|')&&first+page<=file.lines){
    try{
      const nextUrl='/api/lines/'+art+'/'+file.hash+'/'+(first+page)
      const next=pages.get(nextUrl)||((await sourceRows.read(nextUrl,controller.signal))?.rows||[])
      if(next.length&&next[0].length<=4096)markdownNextRow=next[0]
    }catch(error){if(controller.signal.aborted)return}
  }
  // Show the fetched original while independent link metadata is pending.
  // Keep the existing window during scrolling and preserve-scroll updates.
  if(!metadataSettled&&!cachedView&&!keep&&!windowMove&&!savedScroll&&!controller.signal.aborted&&
    epochs.get(id)===epoch&&sourceLoadTickets.get(id)===loadTicket){
    rememberDetachedWindow(id,prior,pane)
    const status=document.createElement('small'), preview=document.createElement('pre')
    status.className='source-preview-status'
    status.setAttribute('role','status')
    status.textContent='原文を表示中 · 紐付けを読み込み中…'
    preview.className='source-loading-preview'
    preview.textContent=rows.map((text,index)=>String(first+index).padStart(6)+'  '+text).join('\n')
    pane.replaceChildren(status,preview)
  }
  controller.loading=true
  let mappedLines,ranges,fenceState
  try{
    const metadata=await metadataTask
    if(metadata.error)throw metadata.error
    ;[mappedLines,ranges,fenceState]=metadata.value
    if(controller.signal.aborted)return
  }catch(error){
    if(!controller.signal.aborted){
      controller.abort()
      if(error.name!=='AbortError'&&epochs.get(id)===epoch&&sourceLoadTickets.get(id)===loadTicket){
        if(retainSlidingWindow){
          $('notice').textContent='関連情報を取得できません。現在の表示範囲を維持します。'
          return
        }
        // Keep the fetched source readable while withholding unverified links.
        rememberDetachedWindow(id,prior,pane)
        mounted.delete(id)
        renderSourceMetadataFailure(pane,rows,first,()=>{
          if(epochs.get(id)!==epoch||sourceLoadTickets.get(id)!==loadTicket)return
          load(id,art,inputActive,target,false,windowMove,archiveFile)
        })
      }
    }
    return
  }finally{controller.loading=false}
  if(ranges){active=ranges.active;selectedIndex=ranges.index}
  if(file.artifactKind==='spec'&&formattedMarkdown&&!fenced)
    fenced=markdownFenceRows(rows,first,fenceState,truncated)
  const tables=cachedView?cachedView.tables:keep&&prior?.tables?prior.tables:file.artifactKind==='spec'&&formattedMarkdown?
    markdownTableRows(rows,first,fenced||new Set(),prior?.art===art&&prior.hash===file.hash?prior.tables||new Set():new Set(),markdownNextRow,fenceState):new Set()
  if(epochs.get(id)!==epoch||controller.signal.aborted||sourceLoadTickets.get(id)!==loadTicket)return
  const key=sourceWindowKey(art,file.hash,first,active,formattedMarkdown,selectedIndex,
    searchHighlight||truncated?.size)
  const windowKey=key&&!truncated?.size?detachedKey:null
  let cachedNodes=null
  if(!keep&&!windowMove){
    let cache=detachedWindows.get(id)
    if(!cache){cache=newDetachedWindowCache();detachedWindows.set(id,cache)}
    rememberDetachedWindow(id,prior,pane)
    if(windowKey&&cache.has(windowKey)){
      cachedNodes=cache.get(windowKey)
      cache.delete(windowKey)
    }
  }
  const controls=file.lines>page?'<form class="paging"><button type="button" data-step="-1">‹</button><input type="number" aria-label="行番号" min="1" max="'+file.lines+'" value="'+target+'"> / '+file.lines+' <button>移動</button><button type="button" data-step="1">›</button>'+(file.lines>1000?'<input type="range" class="source-overview" aria-label="ファイル全体の行位置" min="1" max="'+file.lines+'" value="'+target+'">':'')+'</form>':''
  let syntaxAnalysis=null
  try{
    // Mount usable source and trace controls before a cold syntax worker finishes.
    // Keep scroll-window and existing-view updates on their normal path.
    const deferSyntax=file.artifactKind==='rtl'&&!keep&&!windowMove&&!cachedView&&!syntaxResult
    const result=deferSyntax?{value:{tokens:rows.map(()=>[]),states:[],pending:true}}:(syntaxResult||await syntaxTask)
    if(result.error)throw result.error
    syntaxAnalysis=result.value
  }catch(error){
    if(error.name==='AbortError')return
    $('notice').textContent=error.message+' 原文を表示します。'
    syntaxAnalysis={tokens:rows.map(()=>[]),states:[],failed:true}
  }
  if(controller.signal.aborted||epochs.get(id)!==epoch||sourceLoadTickets.get(id)!==loadTicket)return
  if(savedScroll){
    const latest=latestSourceScroll(savedScroll,pane,prior?.node)
    savedScroll[0]=latest[0];savedScroll[1]=latest[1]
  }
  const domStarted=renderMetrics?performance.now():0
  const codeTokens=syntaxAnalysis?.tokens
  if(keep){
    let dirty=new Set()
    if(prior.syntaxAnalysis?.pending&&syntaxAnalysis&&!syntaxAnalysis.pending&&!syntaxAnalysis.failed){
      for(let i=0;i<rows.length;i++)if(codeTokens?.[i]?.length)dirty.add(first+i)
    }
    if(prior.active!==active||prior.highlightIndex!==selectedIndex){
      const before=prior.highlightIndex||buildHighlightIndex(art,prior.active.filter(a=>a.valid))
      const after=selectedIndex||buildHighlightIndex(art,active.filter(a=>a.valid))
      const last=first+rows.length-1
      if(!samePackedHighlightWindow(before,after,first,last)){
        const candidates=highlightLinesInWindow(before,first,last)
        for(const line of highlightLinesInWindow(after,first,last))candidates.add(line)
        for(const line of changedHighlightRows(before,after,first,rows,truncated,visibleHighlights,candidates))dirty.add(line)
      }
    }
    if(prior.primary?.id!==primary?.id){
      for(const anchor of [prior.primary,primary]){
        const s=anchor?.snapshot?.span
        if(!s)continue
        const last=s.endLine-Number(s.endLine>s.startLine&&s.endColumn===1)
        for(let n=Math.max(first,s.startLine);n<=Math.min(first+rows.length-1,last);n++)dirty.add(n)
      }
    }
    for(const [lo,hi] of dirtyRowRuns(dirty,first,rows.length)){
      const offset=lo-first, end=hi-first, controlCount=Number(!!controls)
      const template=document.createElement('template')
      template.innerHTML=source(art,active,rows.slice(offset,end),lo,selectedIndex,mappedLines,truncated,fenced,file.artifactKind,codeTokens?.slice(offset,end),tables,primary)
      const range=document.createRange()
      range.setStartBefore(pane.children[offset+controlCount])
      range.setEndAfter(pane.children[end-1+controlCount])
      range.deleteContents()
      range.insertNode(template.content)
    }
    if(controls)pane.querySelector('input').value=target
  }else if(windowMove&&controls&&pane.firstElementChild?.classList.contains('paging')&&prior?.art===art&&prior.hash===file.hash&&
    prior.inputActive===inputActive&&prior.primary?.id===primary?.id&&prior.formattedMarkdown===formattedMarkdown&&pane.contains(prior.node)){
    // Preserve the overlapping rows, including selection and DOM identity.
    // Newly exposed runs are parsed together in a detached template.
    const old=Array.from(pane.children), nodes=[old[0]]
    const reuse=rows.map((_,i)=>{
      const n=first+i, j=reusableWindowRow(prior.first,prior.rows,first,rows,i)
      if(j<0||!old[j+1]||prior.syntaxStates?.[j]?.block!==syntaxAnalysis?.states[i]?.block||
        prior.syntaxStates?.[j]?.string!==syntaxAnalysis?.states[i]?.string||!!prior.mappedLines?.has(n)!==!!mappedLines?.has(n)||
        !!prior.truncated?.has(n)!==!!truncated?.has(n)||!!prior.fenced?.has(n)!==!!fenced?.has(n)||
        prior.fenced?.comments?.get(n)!==fenced?.comments?.get(n))return -1
      return j
    })
    for(let i=0;i<rows.length;){
      if(reuse[i]>=0){nodes.push(old[reuse[i]+1]);i++;continue}
      let end=i+1
      while(end<rows.length&&reuse[end]<0)end++
      const template=document.createElement('template')
      template.innerHTML=source(art,active,rows.slice(i,end),first+i,selectedIndex,mappedLines,truncated,fenced,file.artifactKind,codeTokens?.slice(i,end),tables,primary)
      nodes.push(...template.content.children)
      i=end
    }
    const focused=pane.contains(document.activeElement)?document.activeElement:null
    reconcileSourceRows(pane,nodes)
    if(focused&&pane.contains(focused))focused.focus({preventScroll:true})
  }else if(cachedNodes)pane.replaceChildren(...cachedNodes)
  else pane.innerHTML=controls+source(art,active,rows,first,selectedIndex,mappedLines,truncated,fenced,file.artifactKind,codeTokens,tables,primary)
  invalidateMappedRows(pane)
  syncMappedTabStop(pane)
  if(file.artifactKind==='spec'&&formattedMarkdown)syncMarkdownCellTabStops(pane)
  if(renderMetrics){
    window.dispatchEvent(new CustomEvent('sael:render-phase',{detail:{phase:id+'-prepare',ms:domStarted-started}}))
    window.dispatchEvent(new CustomEvent('sael:render-phase',{detail:{phase:id+'-dom',ms:performance.now()-domStarted}}))
  }
  if(requested&&truncated?.has(target)&&lastJump?.artifact===art&&lastJump.snapshot?.span?.startLine===target){
    const button=pane.querySelector('[data-column-line="'+target+'"]')
    if(button)button.dataset.columnStart=lastJump.snapshot.span.startColumn
  }
  mounted.set(id,{art,hash:file.hash,file,archiveFile,rows,first,pageSize:page,active,inputActive,primary,highlightIndex:selectedIndex,truncated,fenced,tables,mappedLines,formattedMarkdown,windowKey,syntaxAnalysis,syntaxStates:syntaxAnalysis?.states,node:pane.firstElementChild})
  if(syntaxAnalysis?.pending){
    syntaxTask.then(result=>{
      // A no-op selection can advance the load ticket or abort a superseded
      // request while leaving this exact window mounted. Only the mounted
      // window owns its deferred decoration.
      if(mounted.get(id)?.syntaxAnalysis!==syntaxAnalysis)return
      const next=requests.get(id)
      if(next?.loading&&!next.signal.aborted&&next.renderActive!==inputActive)return
      if(result.error){$('notice').textContent='RTL構文表示を取得できません。原文を表示しています。';return}
      if(result.value)load(id,art,inputActive,target,true,null,archiveFile)
    })
  }
  sourceLocations.schedule(id)
  if(id==='rtl')window.dispatchEvent(new Event('sael:rtl-view'))
  if(id==='rtl')svFolding.refresh(mounted.get(id),windowMove?null:requested)
  if(id==='rtl'||id==='spec')queueRemoteEdges()
  const highlightChanged=prior?.inputActive!==inputActive||prior?.highlightIndex!==selectedIndex
  const hasHighlights=active.length>0||!!selectedIndex?.packed?.length
  function centerInPane(row){
    if(!row||savedScroll||centerEpoch!==(paneCenterEpochs.get(id)||0))return
    if(requested!=null&&id==='rtl'){
      // Center a newly mounted jump before scroll-driven window sliding can
      // recycle its target row on the next animation frame.
      centerPane.cancel(pane)
      const bounds=pane.getBoundingClientRect(), box=row.getBoundingClientRect()
      const header=controls?pane.firstElementChild.getBoundingClientRect().height:0
      pane.scrollTop+=contextScrollDelta(box,bounds,header,sourceContext)
      const mark=row.querySelector('mark')
      if(mark)pane.scrollLeft+=focusHorizontalDelta(mark.getBoundingClientRect(),bounds)
      return
    }
    // A no-op reload can advance the load ticket before the queued frame.
    // Keep the jump if its row and selection still belong to this pane.
    const owner=current?.id, rtlSelection=explicitRTL
    centerPane(pane,row,!!controls,()=>current?.id===owner&&pane.contains(row)&&
      (id!=='rtl'||explicitRTL===rtlSelection),contextKinds.has(file.artifactKind)?sourceContext:0)
  }
  if(controls){
    const form=pane.firstElementChild
    form.querySelector('input').value=target
    const overview=form.querySelector('.source-overview')
    if(overview){
      overview.value=target
      overview.oninput=()=>{form.querySelector('input[type=number]').value=overview.value}
      // Fetch only when the drag is committed. Intermediate positions do not
      // start requests or change the active trace selection.
      overview.onchange=()=>load(id,art,inputActive,Number(overview.value),false,null,archiveFile)
    }
    form.onsubmit=e=>{e.preventDefault();load(id,art,inputActive,Number(form.querySelector('input').value),false,null,archiveFile)}
    for(const b of form.querySelectorAll('[data-step]')){
      b.onclick=()=>load(id,art,inputActive,Math.min(file.lines,Math.max(1,target+Number(b.dataset.step)*(page-12))),false,null,archiveFile)
    }
    if(!windowMove&&(!keep||requested||highlightChanged&&hasHighlights))centerInPane(pane.children[target-first+1])
  }else if(requested){
    centerInPane(pane.querySelectorAll('.row,.raw')[target-1])
  }else if(hasHighlights&&(!keep||highlightChanged)&&centerEpoch===(paneCenterEpochs.get(id)||0))queueFocus(id)
  if(savedScroll){
    if(pane.scrollLeft!==savedScroll[0])pane.scrollLeft=savedScroll[0]
    if(pane.scrollTop!==savedScroll[1])pane.scrollTop=savedScroll[1]
  }
  if(windowMove){
    const row=pane.children[windowMove.anchor-first+Number(!!controls)]
    if(row){
      pane.scrollTop+=row.getBoundingClientRect().top-pane.getBoundingClientRect().top-windowMove.offset
      pane.scrollLeft=windowMove.x
      if(historyPosition&&historySourcePositions.get(id)===historyPosition){
        historySourcePositions.delete(id)
        if(!historySourcePositions.size)restoringReloadPositions=false
      }
      if(modePosition&&modeResume===modePosition)modeResume=null
    }
    if(resume&&workGuide.take(id,art,file.hash)===resume){
      // Layout and font metrics can settle after the initial source mount.
      // Reapply the logical row offset while the resume request is still active.
      const settle=()=>requestAnimationFrame(()=>requestAnimationFrame(()=>{
        if(sourceLoadTickets.get(id)!==loadTicket||mounted.get(id)?.art!==art)return
        const target=pane.querySelector('[data-source-line="'+resume.line+'"]')
        if(target){
          pane.scrollTop+=target.getBoundingClientRect().top-pane.getBoundingClientRect().top-resume.offset
          pane.scrollLeft=resume.x
        }
      }))
      if(document.readyState==='complete')setTimeout(settle,300)
      else window.addEventListener('load',()=>setTimeout(settle,300),{once:true})
    }
  }
  const linkedAnchor=lastJump?.artifact===art&&lastJump.snapshot?.span?.startLine===target?lastJump:
    active[0]?.artifact===art&&active[0].snapshot?.span?.startLine===target?active[0]:null
  const linkedSpan=linkedAnchor?.snapshot?.span
  const needsLinkedColumn=linkedColumnPanels.has(id)&&!windowMove&&!archiveFile&&requested&&linkedSpan?.startLine===target&&
      ((linkedSpan.endLine>target&&truncated&&[...truncated].some(line=>spanTouchesLine(linkedSpan,line)))||
        (truncated?.has(target)&&linkedSpan.endColumn>sourceColumnLength(rows[target-first]||'')+1))
  if(needsLinkedColumn){
    {
      const priorRequest=linkedColumnRequests.get(id)
      const key=[art,file.hash,target,linkedSpan.startColumn,linkedSpan.endLine,linkedSpan.endColumn].join('/')
      if(priorRequest?.key!==key){
        priorRequest?.controller.abort()
        const request={key,art,hash:file.hash,line:target,anchorId:linkedAnchor.id,controller:new AbortController()}
        linkedColumnRequests.set(id,request)
        showLinkedColumn(linkedColumnPanels.get(id),file,target,linkedSpan,request.controller.signal,
          ()=>linkedColumnRequests.get(id)===request)
      }
    }
  }else if(requested&&linkedColumnRequests.has(id)&&
      lastJump?.id!==linkedColumnRequests.get(id).anchorId){
    linkedColumnRequests.get(id).controller.abort()
    linkedColumnRequests.delete(id)
    linkedColumnPanels.get(id).hidden=true
  }
  notifyRendered(first,hasHighlights)
  if(controller.jump)requestAnimationFrame(()=>requestAnimationFrame(()=>{controller.jump=false}))
  if(id==='spec'||id==='rtl')requestAnimationFrame(()=>{
    if(sourceLoadTickets.get(id)===loadTicket&&(!windowMove&&requested||Date.now()-lastResizeAt>=500))
      selectionKeepers[id==='spec'?0:1].remember()
  })
  workGuide.capture()
  if(page!==currentSourcePage())requestAnimationFrame(refreshSourceWindows)
}
const sourcePrefetch=createPrefetchSlots(3)
function prefetchSource(view,first){
  const {file,archiveFile}=view
  if(archiveFile)return
  const owner=remoteRangeOwners.get(view.inputActive)
  const url='/api/lines/'+file.id+'/'+file.hash+'/'+first
  const key=url+'/'+(owner||'')+'/'+page
  sourcePrefetch.run(key,async signal=>{
    if(file.artifactKind!=='spec')svContextCache.warm(file,first)
    // The visible window length is known from the indexed file. Start link
    // metadata alongside the source read so a selection can reuse both.
    const count=Math.min(page,file.lines-first+1)
    if(count<1)return
    const last=first+count-1
    const params=()=>new URLSearchParams({artifact:file.id,first:String(first),last:String(last)})
    const tasks=[sourceRows.warm(url,signal)]
    const mapKey=file.id+'/'+first+'/'+count
    if(snapshot.lazyAnchors&&!sourceMaps.has(mapKey)){
      warmSourceMap(file.id,first,count)
      if(pendingSourceMaps.has(mapKey))tasks.push(pendingSourceMaps.get(mapKey))
    }
    if(owner){
      const rangeKey=displayWindowKey(owner,file.id,first,last)
      if(!remoteRangePages.has(rangeKey)&&!prefetchedRangeData.has(rangeKey)){
        const query=params();query.set('columns','4096');query.set('format','f64le');query.set('includeNext','1')
        tasks.push(displaySpanReads.read(rangeUrl(owner,query),signal)
          .then(items=>{if(!signal.aborted)prefetchedRangeData.set(rangeKey,items)}))
      }
    }
    const fenceKey=file.id+'/'+file.hash+'/'+first
    if(file.artifactKind==='spec'&&formattedMarkdown&&first>1&&!fenceContexts.has(fenceKey)){
      warmFenceContext(file,first)
      if(pendingFenceContexts.has(fenceKey))tasks.push(pendingFenceContexts.get(fenceKey))
    }
    await Promise.allSettled(tasks)
  })
}
// Shift overlapping source windows near the viewport edges. Keep the first
// visible row at the same pixel position so scrolling can continue naturally.
function firstVisibleSourceIndex(pane,base,count,top){
  if(!pane.classList.contains('sv-has-folded'))return firstRowAfter(count,i=>pane.children[base+i].getBoundingClientRect().bottom,top)
  const rows=visibleFoldedSourceRows(pane)
  const index=firstRowAfter(rows.length,i=>rows[i].getBoundingClientRect().bottom,top)
  return index<0?-1:Number(rows[index].dataset.sourceLine)-Number(pane.children[base].dataset.sourceLine)
}
for(const id of ['spec','rtl','verification']){
  const pane=$(id)
  cancelCenterOnUserInput(pane,centerPane)
  let frame=0, moving=false, retry=0
  function onScroll(){
    if(frame||moving)return
    frame=requestAnimationFrame(async()=>{
      frame=0
      const view=mounted.get(id), file=view?.file
      if(!view||!file||file.lines<=page||pane.hidden||!pane.getClientRects().length)return
      // Programmatic centering can emit scroll events before the target has
      // settled. Sliding the window here would cancel the pending jump.
      if(centerPane.pending(pane)||requests.get(id)?.jump&&!requests.get(id)?.signal.aborted){
        if(!retry)retry=setTimeout(()=>{retry=0;onScroll()},80)
        return
      }
      if(requests.get(id)?.loading){
        // A scroll during metadata loading must be reconsidered once the
        // window is ready, even if the user has stopped scrolling.
        if(!retry)retry=setTimeout(()=>{retry=0;onScroll()},80)
        return
      }
      const bottom=pane.scrollHeight-pane.clientHeight-pane.scrollTop
      // A folded unit can extend past this source window. Its skip control
      // opens the following line without mounting the hidden source rows.
      if(id==='rtl'&&bottom<48&&pane.querySelector('.sv-fold-skip:not([hidden])'))return
      const lastFirst=Math.max(1,file.lines-page+1)
      if(bottom<800&&view.first<lastFirst)prefetchSource(view,Math.min(lastFirst,view.first+sourceStep))
      else if(pane.scrollTop<800&&view.first>1)prefetchSource(view,Math.max(1,view.first-sourceStep))
      const direction=bottom<48&&view.first+view.rows.length<=file.lines?1:
        pane.scrollTop<32&&view.first>1?-1:0
      if(!direction)return
      const top=pane.getBoundingClientRect().top+32
      const base=Number(pane.firstElementChild?.classList.contains('paging'))
      // Rows are vertically ordered, including wrapped Markdown rows.
      // Probe only logarithmically many rectangles at a window boundary.
      if(pane.children.length<base+view.rows.length)return
      const index=firstVisibleSourceIndex(pane,base,view.rows.length,top)
      if(index<0)return
      const anchor=view.first+index
      const first=slidingSourceFirst(view.first,anchor,file.lines,page,direction)
      if(first===view.first)return
      if(anchor<first||anchor>=first+page)return
      const offset=pane.children[base+index].getBoundingClientRect().top-pane.getBoundingClientRect().top
      moving=true
      try{await load(id,view.art,view.inputActive,anchor,false,{first,anchor,offset,x:pane.scrollLeft},view.archiveFile)}
      finally{moving=false}
    })
  }
  pane.addEventListener('scroll',onScroll,{passive:true})
}
// Refit source windows after viewport changes while keeping the first visible
// source row at its previous pixel offset.
function refreshSourceWindows(){
  for(const id of ['spec','rtl','verification']){
    const pane=$(id), view=mounted.get(id)
    if(!view||view.pageSize===page||!pane.contains(view.node)||!pane.getClientRects().length)continue
    const base=Number(pane.firstElementChild?.classList.contains('paging'))
    if(pane.children.length<base+view.rows.length)continue
    const bounds=pane.getBoundingClientRect()
    const index=firstVisibleSourceIndex(pane,base,view.rows.length,bounds.top+(base?32:0))
    if(index<0)continue
    const anchor=view.first+index, row=pane.children[base+index]
    const first=sourceWindowFirst(anchor,view.file.lines,page)
    const move={first,anchor,offset:row.getBoundingClientRect().top-bounds.top,x:pane.scrollLeft}
    load(id,view.art,view.inputActive,anchor,false,move,view.archiveFile).then(()=>{
      if(Date.now()-lastResizeAt<1000)selectionKeepers[id==='spec'?0:id==='rtl'?1:-1]?.restore()
    }).catch(error=>{
      if(error.name!=='AbortError')$('notice').textContent='表示範囲を更新できませんでした。'
    })
  }
}
let sourceResizeFrame=0
window.addEventListener('resize',()=>{
  if(sourceResizeFrame)return
  sourceResizeFrame=requestAnimationFrame(()=>{
    sourceResizeFrame=0
    const next=viewportSourcePage()
    if(next!==page){page=next;sourceStep=sourceWindowStep(page)}
    refreshSourceWindows()
  })
},{passive:true})
// A window or pane resize keeps the item under review in view if it was in view before the resize.
let lastResizeAt=0,keepTimer=0
const selectionKeepers=[
  keepSelectionVisible($('spec'),null,()=>Date.now()-lastResizeAt<500),
  keepSelectionVisible($('rtl'),null,()=>Date.now()-lastResizeAt<500)]
window.addEventListener('sael:split-start',()=>{
  for(const keeper of selectionKeepers)keeper.remember()
})
window.addEventListener('sael:layout-save-failed',event=>{
  let note=document.getElementById('layout-save-error')
  if(!note){
    note=document.createElement('p');note.id='layout-save-error';note.setAttribute('role','alert')
    note.style.cssText='position:fixed;right:12px;bottom:12px;margin:0;padding:6px 10px;background:#fff3cd;color:#000;border:1px solid #b58900;z-index:50'
    document.body.append(note)
  }
  note.textContent='レイアウトの保存に失敗しました（'+event.detail.key+'）。保存済みの設定は変更されていません。'
})
window.addEventListener('sael:split-settled',()=>{
  lastResizeAt=Date.now()
  requestAnimationFrame(()=>{for(const keeper of selectionKeepers)keeper.restore()})
})
window.addEventListener('resize',()=>{
  lastResizeAt=Date.now()
  clearTimeout(keepTimer)
  keepTimer=setTimeout(()=>{for(const keeper of selectionKeepers)keeper.restore()},300)
},{passive:true})
const markdownRenderCache=createMarkdownRenderCache()
function source(art,active,rows,first,selectedIndex,mappedLines=null,truncated=null,fenced=null,artifactKind=null,codeTokens=null,tables=null,primary=null){
  const sourceKind=artifactKind||db.get(art)?.artifactKind
  const markdown=sourceKind==='spec', plain=sourceKind==='log'
  const index=spans.get(art)
  const syntaxRows=markdown||plain?null:(codeTokens||syntaxForWindow(rows).tokens)
  const activeRows=selectedIndex?null:sourceWindowSpans(active,first,rows.length)
  return rows.map((text,i)=>{
    const n=i+first
    const mapped=mappedLines?mappedLines.has(n):hasAnchorAt(index,n)
    const matched=[]
    let columns=null
    if(selectedIndex){
      const paint=sourcePaintSpans(selectedIndex,n,text)
      columns=paint.columns
      for(const span of paint.spans)matched.push(span)
    }else for(const span of activeRows.next().value)matched.push(span)
    // Remote paint windows contain approved ranges. An explicitly selected
    // proposal is also visible, without replacing the remote approved window.
    includePrimaryPaint(matched,primary,art,n)
    const linked=matched.length>0
    const traceCount=matched.length
    if(searchHighlight?.artifact===art&&spanTouchesLine(searchHighlight.span,n))matched.push(searchHighlight.span)
    const rowClass=(markdown?'raw':'row')+(matched.length?' selected':'')+(mapped?' mapped':'')
    const indent=!markdown&&!plain?codeIndentGuides(text):0
    const hitAttrs=' data-source-line="'+n+'" data-source-artifact="'+art+'"'+
      (indent?' data-indent="'+indent+'"':'')+
      (linked?' data-linked="1"':'')+(mapped?' tabindex="-1" role="button" aria-label="L'+n+' 関連要求を表示" data-hit="1" data-artifact="'+art+'" data-line="'+n+'"':'')
    let beyond=null
    if(truncated?.has(n)){
      const visible=columns?.length??sourceColumnLength(text)
      const crosses=matched.some(s=>s.startLine<=n&&(s.startLine<n||s.startColumn<=visible+1)&&
        (s.endLine>n||s.endColumn>visible+1))
      beyond=crosses?visible+1:(matched.find(s=>s.startLine===n&&s.startColumn>visible)?.startColumn||
        nextHighlightColumn(selectedIndex,n,visible))
    }
    const jumpColumn=lastJump?.artifact===art&&lastJump.snapshot?.span?.startLine===n?
      lastJump.snapshot.span.startColumn:0
    const more=truncated?.has(n)?'<button class="column-more" data-column-art="'+art+'" data-column-line="'+n+
      '" data-column-start="'+(jumpColumn>4096?jumpColumn:beyond||1)+'">列を開く…</button>':''
    if(markdown&&formattedMarkdown&&!truncated?.has(n)){
      const length=columns?.length??sourceColumnLength(text)
      const intervals=matched.map(s=>[s.startLine===n?s.startColumn-1:0,s.endLine===n?s.endColumn-1:length])
      const inFence=!!fenced?.has(n), inTable=!!tables?.has(n), commentEnd=fenced?.comments?.get(n)??null
      const cacheKey=!matched.length?markdownRenderKey(snapshot.snapshotId,art,db.get(art)?.path||'',
        text,inFence,inTable,commentEnd):null
      let rendered=cacheKey?markdownRenderCache.get(cacheKey):null
      if(!rendered){
        rendered=markdownLine(text,intervals,inFence,
          target=>diagramReference(db.get(art)?.path||'',target,diagramPaths),inTable,
          target=>projectReference(db.get(art)?.path||'',target,artifactPaths)?.id,commentEnd)
        if(cacheKey)markdownRenderCache.set(cacheKey,rendered)
      }
      const math=!inFence&&commentEnd===null&&text.includes('$')?mathExpressions(text):[]
      const previews=math.map((expression,i)=>'<button type="button" class="md-math-preview" data-math-source="'+
        esc(expression)+'" aria-label="数式 '+(i+1)+' を表示">数式 '+(i+1)+'</button>').join('')
      const block=fenced?.mathStarts?.has(n)?'<button type="button" class="md-math-preview" data-math-block="'+n+'" data-math-art="'+art+'">数式ブロック</button>':''
      return '<div class="'+rowClass+' md-rendered '+rendered.className+'"'+hitAttrs+'><span class="num">'+n+'</span>'+rendered.html+previews+block+'</div>'
    }
    const prefix='<div class="'+rowClass+'"'+hitAttrs+'><span class="num">'+n+'</span>'
    const finish=body=>prefix+(truncated?.has(n)?more+'<span class="source-line-excerpt">'+body+'</span>':body)+'</div>'
    if(!matched.length)return finish(markdown||plain?esc(text):renderSvSlice(text,syntaxRows[i],0,text.length,esc))
    columns??=sourceColumns(text)
    const length=columns.length
    // Most source rows have one painted range. Avoid building and sorting an
    // event map for this common case; overlapping primary boundaries still
    // use the general path below.
    if(matched.length===1){
      const range=singlePaintRange(matched[0],n,length,primaryPaintSpan(primary,art))
      if(range){
        const {start,end,primary:overlaps}=range
        const render=(a,b)=>{
          const from=columns.offsetAt(a), to=columns.offsetAt(b)
          return markdown||plain?esc(text.slice(from,to)):renderSvSlice(text,syntaxRows[i],from,to,esc)
        }
        return finish(render(0,start)+'<mark'+(overlaps?' class="primary-link"':'')+
          (traceCount?' data-trace-paint':'')+'>'+
          render(start,end)+'</mark>'+render(end,length))
      }
    }
    const intervals=matched.map(s=>[Math.max(0,s.startLine===n?s.startColumn-1:0),
      Math.min(length,s.endLine===n?s.endColumn-1:length)])
    const events=new Map()
    const traceEvents=traceCount>0&&traceCount<intervals.length?new Map():null
    for(let interval=0;interval<intervals.length;interval++){
      const [start,end]=intervals[interval]
      if(end<=start)continue
      events.set(start,(events.get(start)||0)+1)
      events.set(end,(events.get(end)||0)-1)
      if(traceEvents&&interval<traceCount){
        traceEvents.set(start,(traceEvents.get(start)||0)+1)
        traceEvents.set(end,(traceEvents.get(end)||0)-1)
      }
    }
    const primarySpan=primaryPaintSpan(primary,art)
    let primaryStart=0,primaryEnd=0
    if(primarySpan&&primarySpan.startLine<=n&&primarySpan.endLine>=n){
      primaryStart=Math.max(0,primarySpan.startLine===n?primarySpan.startColumn-1:0)
      primaryEnd=Math.min(length,primarySpan.endLine===n?primarySpan.endColumn-1:length)
      if(primaryEnd>primaryStart){
        if(!events.has(primaryStart))events.set(primaryStart,0)
        if(!events.has(primaryEnd))events.set(primaryEnd,0)
      }
    }
    const cuts=[...new Set([0,length,...events.keys()])].sort((a,b)=>a-b)
    let covering=0, traceCovering=0
    const renderSlice=markdown||plain?null:createSvSliceRenderer(text,syntaxRows[i],esc)
    const content=cuts.slice(1).map((end,j)=>{
      const start=cuts[j]
      covering+=events.get(start)||0
      traceCovering+=traceEvents?.get(start)||0
      const from=columns.offsetAt(start), to=columns.offsetAt(end)
      const rendered=renderSlice?renderSlice(from,to):esc(text.slice(from,to))
      const trace=traceCount>0&&(traceCount===intervals.length||traceCovering>0)
      return covering>0?'<mark'+(start>=primaryStart&&start<primaryEnd?' class="primary-link"':'')+
        (trace?' data-trace-paint':'')+'>'+rendered+'</mark>':rendered
    }).join('')
    return finish(content)
  }).join('')
}
const fieldOffsets=new Map(), noTraces=[]
function fieldKey(pattern,kind,field){return JSON.stringify([pattern,kind,field])}
function remoteFieldKey(pattern,kind,field,start){return JSON.stringify([pattern,kind,field,start])}
function loadedFieldAnchors(pattern,field,kind='observed'){
  const pages=fieldLoaded.get(fieldKey(pattern,kind,field))
  return pages?[...pages.values()].flatMap(page=>page.items):[]
}
const fieldErrors=new Map()
function ensureRemoteField(pattern,kind,field,start){
  const key=remoteFieldKey(pattern,kind,field,start)
  if(fieldPageCache.has(key)||fieldPending.has(key)||fieldErrors.has(key))return
  const task=queueField(async()=>{
    const query=new URLSearchParams({kind,field,start:String(start)})
    const controller=new AbortController(), timeout=setTimeout(()=>controller.abort(),15000)
    try{
      const url=kind==='requirements' ? browse+'pattern-owners/'+pattern+'?start='+start :
        browse+'pattern-field/'+pattern+'?'+query
      const response=await fetch(url,{signal:controller.signal})
      if(!response.ok)throw Error('対応リンクを取得できません。')
      const page=await response.json()
      if(kind!=='requirements')for(const item of page.items)if(!db.has(item.anchor.id))db.set(item.anchor.id,item.anchor)
      fieldPageCache.set(key,page)
      const group=fieldKey(pattern,kind,field)
      if(!fieldLoaded.has(group))fieldLoaded.set(group,new Map())
      fieldLoaded.get(group).set(start,page)
      while(fieldPageCache.size>128){
        const oldest=fieldPageCache.keys().next().value
        const [p,k,f,s]=JSON.parse(oldest), g=fieldKey(p,k,f), pages=fieldLoaded.get(g)
        pages?.delete(s)
        if(!pages?.size)fieldLoaded.delete(g)
        fieldPageCache.delete(oldest)
      }
    }finally{clearTimeout(timeout)}
  }).catch(error=>{
    fieldErrors.set(key,error.message)
    while(fieldErrors.size>128)fieldErrors.delete(fieldErrors.keys().next().value)
  }).finally(()=>{
    fieldPending.delete(key)
    preserveSpecScroll=true;preserveRightScroll=true;scheduleRender()
  })
  fieldPending.set(key,task)
}
function remoteFieldContents(p,kind,field,summary){
  if(!summary?.total)return kind==='observed'?'<small>観測リンクなし</small>':''
  const offset=fieldOffsets.get(fieldKey(p.id,kind,field))||0
  const key=remoteFieldKey(p.id,kind,field,offset), page=fieldPageCache.get(key)
  if(!page){
    const error=fieldErrors.get(key)
    return '<button data-field-load="1">'+(error?'再試行':'リンクを表示')+' · '+summary.total+' 件</button>'
  }
  const buttons=page.items.map(({anchor:a,approved,traceId})=>button(a.id,(approved?'承認 · ':'候補 · ')+
    (kind==='stimulus'?'刺激コード':
      ({sva:'SVA',test:'テスト',uvm:'UVM',checker:'Checker',coverage:'Coverage',rtl:'RTL'}[
        db.get(a.artifact)?.artifactKind]||'原文'))+' ↗ L'+line(a))+
    '<button data-review-trace="'+esc(traceId)+'">レビュー</button>').join('')
  return buttons+(page.total>20?
    '<button data-field-page="'+Math.max(0,offset-20)+'" '+(offset===0?'disabled':'')+'>前へ</button>'+
    '<small>'+(offset+1)+'–'+(offset+page.items.length)+' / '+page.total+'</small>'+
    '<button data-field-page="'+(offset+20)+'" '+(offset+20>=page.total?'disabled':'')+'>次へ</button>':'')
}
function fieldContents(p,kind,field){
  const key=fieldKey(p.id,kind,field)
  if(kind==='requirements'){
    const total=snapshot.deferredPatternOwners?.[p.id]
    if(total){
      const offset=fieldOffsets.get(key)||0
      const page=fieldPageCache.get(remoteFieldKey(p.id,kind,field,offset))
      if(!page)return '<button data-field-load="1">要求を表示 · '+total+' 件</button>'
      return '<small>関連要求 · '+page.total+' 件</small>'+
        page.items.map(id=>button(id,short({id}))).join('')+
        fieldControls({start:offset,total:page.total,items:page.items,
          previous:offset>0?offset-20:null,next:offset+20<page.total?offset+20:null})
    }
    const ids=[...new Set([...p.requirements,...reverse([p.id]).map(r=>r.id)])]
    const page=fieldPage(ids,fieldOffsets.get(key)||0)
    return page.items.map(id=>button(id,short(db.get(id)||{id}))).join('')+fieldControls(page)
  }
  if(deferredPatterns.has(p.id)){
    const summary=deferredPatterns.get(p.id).get(kind+'/'+field)
    const kinds=Object.keys({...summary?.approvedFirst,...summary?.candidateFirst})
    return remoteFieldContents(p,kind,field,summary)+(kind==='observed'&&!hasCheckerObservation(kinds)
      ?'<small>SVA/Checkerリンクなし</small>':'')
  }
  let page,approved
  const offset=fieldOffsets.get(key)||0
  if(kind==='stimulus'){
    const traces=tracesForField(outgoing.get(p.id+'/realized_by')||noTraces,field)
    page=traceAnchorPage(traces,offset,graphRevision,lookupFieldAnchor)
    approved=page.approved
  }else{
    const ids=observedByCheckpoint.get(p.id)?.get(field)||noTraces
    page=projectedFieldPage(ids,offset,graphRevision,projectObservedAnchor)
    approved=listMembership(approvedVerificationByCheckpoint.get(p.id)?.get(field)||noTraces,graphRevision)
  }
  const buttons=page.items.map(a=>button(a.id,(approved.has(a.id)?'承認 · ':'候補 · ')+
    (kind==='stimulus'?'刺激コード':
      ({sva:'SVA',test:'テスト',uvm:'UVM',checker:'Checker',coverage:'Coverage',rtl:'RTL'}[
        db.get(a.artifact)?.artifactKind]||'原文'))+' ↗ L'+line(a))).join('')
  const checkerMissing=kind==='observed'&&!hasCheckerObservation(observationKinds(
    observedByCheckpoint.get(p.id)?.get(field)||[],id=>db.get(id)))
  return buttons+(!buttons&&kind==='observed'?'<small>観測リンクなし</small>':'')+
    (checkerMissing?'<small>SVA/Checkerリンクなし</small>':'')+fieldControls(page)
}
function lookupFieldAnchor(id){return db.get(id)}
function projectObservedAnchor(id){
  const anchor=db.get(id)
  return anchor?.valid?[anchor]:[]
}
function fieldControls(page){
  return page.total>20?
    '<button data-field-page="'+(page.previous??0)+'" '+(page.previous===null?'disabled':'')+'>前へ</button>'+
    '<small>'+(page.start+1)+'–'+(page.start+page.items.length)+' / '+page.total+'</small>'+
    '<button data-field-page="'+(page.next??page.start)+'" '+(page.next===null?'disabled':'')+'>次へ</button>':''
}
function fieldLinks(p,kind,field){
  return '<span data-field-pattern="'+esc(p.id)+'" data-field-kind="'+kind+'" data-field-id="'+esc(field)+'">'+
    fieldContents(p,kind,field)+'</span>'
}
const patternSectionOffsets=new Map(), checkpointFocus=new Map()
function rememberPatternSection(key,offset){
  patternSectionOffsets.delete(key);patternSectionOffsets.set(key,offset)
  while(patternSectionOffsets.size>768)patternSectionOffsets.delete(patternSectionOffsets.keys().next().value)
}
function patternSection(p,section){
  const key=p.id+'/'+section, items=p[section]||[]
  if(section==='expected'&&selectedPattern===p.id&&selectedCheckpoint&&checkpointFocus.get(p.id)!==selectedCheckpoint){
    const index=itemPosition(items,selectedCheckpoint)
    if(index>=0)rememberPatternSection(key,Math.floor(index/20)*20)
    checkpointFocus.set(p.id,selectedCheckpoint)
    while(checkpointFocus.size>256)checkpointFocus.delete(checkpointFocus.keys().next().value)
  }
  return fieldPage(items,patternSectionOffsets.get(key)||0)
}
function patternSectionControls(section,page){
  if(page.total<=20)return ''
  return '<span class="pattern-section-pages"><button data-section="'+section+'" data-section-page="'+(page.previous??0)+'" '+
    (page.previous===null?'disabled':'')+'>前へ</button><small>'+section+' '+(page.start+1)+'–'+(page.start+page.items.length)+' / '+page.total+
    '</small><button data-section="'+section+'" data-section-page="'+(page.next??page.start)+'" '+(page.next===null?'disabled':'')+'>次へ</button></span>'
}
const checkpointPatterns=new Map()
function checkpointTable(p,expected){
  checkpointPatterns.delete(p.id);checkpointPatterns.set(p.id,p)
  while(checkpointPatterns.size>128)checkpointPatterns.delete(checkpointPatterns.keys().next().value)
  if(!expected.items.length)return '<small>期待結果が未定義です。</small>'
  const rows=expected.items.map(cp=>{
    const stimulus=stimulusForCheckpoint(p,cp)
    return '<tr class="'+(selectedPattern===p.id&&selectedCheckpoint===cp.id?'selected-cp':'')+'">'+
      '<td>'+(stimulus?'<small>'+esc(stimulus.id)+' · '+esc(stimulusTiming(stimulus))+'</small><br>'+
        esc(stimulus.action)+'<br>'+fieldLinks(p,'stimulus',stimulus.id):'刺激参照を解決できません')+'</td>'+
      '<td><button class="cp-select" data-checkpoint="'+esc(cp.id)+'" aria-pressed="'+
        (selectedPattern===p.id&&selectedCheckpoint===cp.id)+'">'+esc(cp.id)+'</button><br>'+esc(cp.expected)+
        '<br><small>'+esc(cp.timing)+' · '+esc(cp.observables.join(', '))+'</small>'+
        '<br><button type="button" data-checkpoint-obligations="'+esc(cp.id)+'" data-pattern-id="'+esc(p.id)+'">'+
        '検証義務 · '+(cp.obligationRefs?.length||0)+' 件</button></td>'+
      '<td><span data-observed-checkpoint="'+esc(cp.id)+'">'+fieldLinks(p,'observed',cp.id)+'</span></td>'+
      '<td><button type="button" data-checkpoint-evidence="'+esc(cp.id)+'" data-pattern-id="'+esc(p.id)+
        '" aria-expanded="false">証跡を確認</button><div class="checkpoint-evidence" hidden></div></td></tr>'
  }).join('')
  return '<div class="checkpoint-table-wrap"><table class="checkpoint-table"><thead><tr>'+
    '<th>刺激</th><th>期待・時点・観測信号</th><th>対応コード</th><th>実行判定</th></tr></thead><tbody>'+
    rows+'</tbody></table></div>'
}
function pattern(p){
  const pre=patternSection(p,'preconditions'), stim=patternSection(p,'stimulus'), expected=patternSection(p,'expected')
  const refLinks=fieldLinks(p,'requirements','requirements')
  const stimulus=stim.items.map(step=>
    '<span>'+esc(step.action)+'</span> <span data-stimulus="'+esc(step.id)+'">'+
    fieldLinks(p,'stimulus',step.id)+'</span>').join(' / ')
  return '<article data-id="'+esc(p.id)+'" class="pattern-card'+(selectedPattern===p.id?' active':'')+'"><small>'+p.id+'　/　'+esc(p.method)+'</small><strong>'+esc(p.title)+'</strong>'+
    (deferredPatterns.has(p.id)?'<small>大量リンクのため、各項目のリンクを必要時に取得します。</small>':'')+
    '<small>Profile · '+esc((p.profiles||[]).join(', '))+
    ((p.profiles||[]).includes(snapshot.profileId)?'':' · 現在のProfile対象外')+'</small>'+refLinks+
    '<p><small>前提　</small>'+esc(pre.items.map(x=>x.text).join(' / '))+patternSectionControls('preconditions',pre)+'</p>'+
    '<p><small>刺激　</small>'+stimulus+patternSectionControls('stimulus',stim)+'</p>'+
    checkpointTable(p,expected)+patternSectionControls('expected',expected)+'</article>'
}
const compareSvaOffsets=new Map(), compareSvaSelections=new Map()
const comparePreviews=new Map()
function cancelComparePreviews(){
  for(const controller of comparePreviews.values())controller.abort()
  comparePreviews.clear()
}
let compareSyntaxRequest=null
let comparePatterns=false, compareKey='', compareRequest=null, compareEvidenceRequest=null, compareOwner='', compareOffset=0
let threePane=false, priorCompare=false, priorRightKind='rtl', priorThreeLeft=null
const compareSectionOffsets=new Map()
let compareCheckpointFocus=''
let evidencePaneRequest=null
const evidenceStates={pass:'PASS',fail:'FAIL',not_run:'未実行',inconclusive:'判定不能',blocked:'保留',
  stale:'旧版',demo:'DEMO',multiple:'複数実行',other_profile:'不適用（別profile）'}
const compareEvidenceCache=new Map()
const evidenceRunSelections=new Map()
const inlineEvidenceRequests=new WeakMap()
const comparePanel=$('compare-patterns'), compareToggle=$('compare-pattern-toggle')
async function loadCompareEvidence(container,pattern,checkpoint,start=0,dedicated=false,inline=false,statusFilter=null){
  if(inline)inlineEvidenceRequests.get(container)?.abort()
  else if(dedicated)evidencePaneRequest?.abort()
  else compareEvidenceRequest?.abort()
  const controller=new AbortController()
  if(inline)inlineEvidenceRequests.set(container,controller)
  else if(dedicated)evidencePaneRequest=controller
  else compareEvidenceRequest=controller
  const key=[pattern,checkpoint,start,statusFilter||'all'].join('/')
  container.textContent='実行証跡を取得中…'
  try{
    const {compareEvidenceRuns,renderEvidenceAudit,displayEvidenceValue,checkpointAuditLabel,mountLogComparison}=await import('../features/verification-plan/result-evidence-audit.mjs')
    if(controller.signal.aborted)return
    let data=compareEvidenceCache.get(key)
    if(!data){
      const query=new URLSearchParams({checkpoint,start:String(start),size:'20'})
      if(statusFilter)query.set('filter',statusFilter)
      const response=await fetch(browse+'checkpoint-evidence/'+pattern+'?'+query,{signal:controller.signal})
      if(!response.ok)throw Error('実行証跡を取得できません。')
      data=await response.json()
      if(controller.signal.aborted)return
      if(compareEvidenceCache.size>=64)compareEvidenceCache.delete(compareEvidenceCache.keys().next().value)
      compareEvidenceCache.set(key,data)
    }
    if(controller.signal.aborted)return
    const labels=evidenceStates
    const freshness={current:'現行',stale:'旧版',demo:'DEMO',blocked:'無効',other_profile:'別Profile'}
    const commandChecks={matched:'コマンド記録一致',invalid:'コマンド記録無効',unverified:'コマンド未照合'}
    const title=document.createElement('strong')
    title.textContent='チェックポイント記録 · '+(labels[data.state]||data.state)+
      (data.auditState==='SUSPECT'?' · 証跡要確認':data.auditState==='UNVERIFIED'?' · 比較件数未確認':
        data.auditState==='CONFLICT'?' · 同一 Run の PASS / FAIL 矛盾 '+data.conflictCount+' 件':
        data.auditState==='AMBIGUOUS'?' · 複数記録':'')
    container.dataset.evidenceKey=[pattern,checkpoint].join('/')
    container.dataset.otherProfile=String(data.items.some(item=>item.freshness==='other_profile'))
    container.replaceChildren(title)
    if(data.conflictExample){
      const conflict=data.conflictExample,nav=document.createElement('nav')
      nav.textContent='矛盾した記録 · '+conflict.runId+' '
      for(const verdict of ['pass','fail']){
        const index=conflict[verdict],jump=document.createElement('button')
        jump.textContent=evidenceStates[verdict]+' を表示（全件中 '+(index+1)+' 件目）'
        jump.onclick=()=>loadCompareEvidence(container,pattern,checkpoint,Math.floor(index/20)*20,dedicated,inline)
        nav.append(jump)
      }
      container.append(nav)
    }
    const selectionKey=JSON.stringify([pattern,checkpoint])
    let selection=evidenceRunSelections.get(selectionKey)
    if(!selection){
      selection={runs:new Map()}
      if(evidenceRunSelections.size>=32)evidenceRunSelections.delete(evidenceRunSelections.keys().next().value)
    }
    evidenceRunSelections.delete(selectionKey)
    evidenceRunSelections.set(selectionKey,selection)
    function cancelPair(){
      selection.pending?.abort()
      selection.pending=null
    }
    cancelPair()
    function syncChoices(){
      for(const button of container.querySelectorAll('[data-run-compare]'))
        button.setAttribute('aria-pressed',String(selection.runs.has(button.dataset.runCompare)))
    }
    const comparison=document.createElement('section')
    comparison.setAttribute('aria-label','実行条件比較')
    const choices=document.createElement('div'), comparisonTable=document.createElement('div')
    comparison.append(choices,comparisonTable);container.append(comparison)
    let disposeLogs
    function renderRunComparison(){
      disposeLogs?.()
      choices.replaceChildren();comparisonTable.replaceChildren()
      for(const [id,run] of selection.runs){
        const remove=document.createElement('button');remove.type='button'
        remove.textContent=run.runId+' · '+run.recordId+' ×'
        remove.onclick=()=>{cancelPair();selection.runs.delete(id);renderRunComparison();syncChoices()}
        choices.append(remove)
      }
      if(selection.runs.size!==2){comparisonTable.textContent='比較する Run を2件選択してください。';return}
      const [a,b]=selection.runs.values(), table=document.createElement('table')
      const appendRow=(values,heading=false)=>{
        const tr=document.createElement('tr')
        for(const value of values){const td=document.createElement(heading?'th':'td');td.textContent=value;td.style.overflowWrap='anywhere';tr.append(td)}
        table.append(tr)
      }
      appendRow(['項目',a.runId,b.runId,'比較'],true)
      appendRow(['記録 ID',a.recordId,b.recordId,'個別記録'])
      appendRow(['記録結果',labels[a.status]||a.status,labels[b.status]||b.status,
        a.runId===b.runId&&a.status!==b.status?'同一 Run 内の相違':'個別結果'])
      appendRow(['理由',a.reason,b.reason,'記録内容'])
      const location=r=>r.span&&r.artifactId?r.artifactId+' L'+r.span.startLine+'–'+r.span.endLine:'未記録'
      appendRow(['証跡位置',location(a),location(b),'原文参照'])
      for(const field of compareEvidenceRuns(a,b)){
        appendRow([field.key,displayEvidenceValue(field.left),displayEvidenceValue(field.right),
          field.state==='unknown'?'不明':field.state==='same'?'一致':'変更'])
      }
      disposeLogs=mountLogComparison(comparisonTable,[a,b],{snapshot,lookup:id=>db.get(id),
        open:(...args)=>artifactTabs.openFile(...args),signal:controller.signal})
      comparisonTable.append(table)
    }
    renderRunComparison()
    const pageSummary=document.createElement('p')
    pageSummary.textContent='FAIL 記録 '+(data.failureCount??data.items.filter(item=>item.status==='fail').length)+
      ' 件 · 全 '+(data.allCount??data.total)+' 件 · 版と実行結果は個別に確認してください。'
    container.append(pageSummary)
    const filter=document.createElement('button');filter.type='button';filter.textContent='FAIL のみ'
    filter.setAttribute('aria-pressed',String(statusFilter==='fail'));container.append(filter)
    if(data.conflictRecordCount){
      const conflicts=document.createElement('button')
      conflicts.type='button'
      conflicts.textContent='矛盾した記録のみ（'+data.conflictRecordCount+' 件）'
      conflicts.setAttribute('aria-pressed',String(statusFilter==='conflict'))
      conflicts.onclick=()=>loadCompareEvidence(container,pattern,checkpoint,0,dedicated,inline,
        statusFilter==='conflict'?null:'conflict')
      container.append(conflicts)
    }
    if(statusFilter){
      const all=document.createElement('button')
      all.type='button';all.textContent='全件に戻す'
      all.onclick=()=>loadCompareEvidence(container,pattern,checkpoint,0,dedicated,inline)
      container.append(all)
    }
    if(data.total)pageSummary.textContent+=' 表示 '+(start+1)+'–'+(start+data.items.length)+' / '+data.total+' 件'
    for(const item of data.items){
      const row=document.createElement('div')
      row.className='checkpoint-evidence-row'
      row.textContent=item.runId+' · '+(freshness[item.freshness]||item.freshness)+
        ' · '+(item.profileId||'Profile未記録')+(item.provenance==='synthetic'?' · DEMO':'')+' · '+
        (labels[item.status]||item.status)+' · '+(commandChecks[item.commandCheck]||'コマンド未照合')+' · '+item.reason
      row.title='コマンド記録の内容を照合します。実行主体や実行事実の認証は行いません。'
      const compare=document.createElement('button');compare.type='button';compare.textContent='比較対象'
      compare.dataset.runCompare=item.recordId;compare.setAttribute('aria-pressed',String(selection.runs.has(item.recordId)))
      compare.onclick=()=>{
        cancelPair()
        if(selection.runs.has(item.recordId))selection.runs.delete(item.recordId)
        else{if(selection.runs.size===2)selection.runs.delete(selection.runs.keys().next().value);selection.runs.set(item.recordId,item)}
        syncChoices()
        renderRunComparison()
      }
      row.append(' ',compare)
      const audit=document.createElement('details'), auditTitle=document.createElement('summary')
      auditTitle.textContent='証跡の確認事項'
      audit.append(auditTitle,renderEvidenceAudit(item));row.append(audit)
      const auditLabel=checkpointAuditLabel(item.resultAudit)
      if(Number.isInteger(item.oppositeVerdictIndex)){
        const opposite=document.createElement('button')
        opposite.textContent='同じ Run の '+(item.status==='pass'?'FAIL':'PASS')+' を先頭に表示'
        opposite.onclick=()=>loadCompareEvidence(container,pattern,checkpoint,item.oppositeVerdictIndex,dedicated,inline)
        const pair=document.createElement('button'),notice=document.createElement('span')
        pair.type='button';pair.textContent='矛盾した2件を比較'
        notice.setAttribute('role','status')
        pair.onclick=async()=>{
          cancelPair()
          const pending=selection.pending=new AbortController()
          const stop=()=>pending.abort()
          controller.signal.addEventListener('abort',stop,{once:true})
          pair.disabled=true;notice.textContent='比較対象を取得中…'
          try{
            const query=new URLSearchParams({checkpoint,start:String(item.oppositeVerdictIndex),size:'1'})
            const response=await fetch(browse+'checkpoint-evidence/'+pattern+'?'+query,{signal:pending.signal})
            if(!response.ok)throw Error('比較対象を取得できません。')
            const other=(await response.json()).items?.[0]
            if(pending.signal.aborted||controller.signal.aborted||!row.isConnected)return
            if(!other||other.runId!==item.runId||other.recordId===item.recordId||
              other.status!==(item.status==='pass'?'fail':'pass')||other.freshness!=='current'||
              other.profileId!==item.profileId||other.provenance==='synthetic')
              throw Error('比較対象の版または記録が一致しません。')
            selection.runs=new Map([[item.recordId,item],[other.recordId,other]])
            notice.textContent=''
            renderRunComparison();syncChoices()
            comparison.scrollIntoView({block:'nearest'})
          }catch(error){if(!pending.signal.aborted)notice.textContent=error.message}
          finally{
            controller.signal.removeEventListener('abort',stop)
            if(selection.pending===pending)selection.pending=null
            if(pending.signal.aborted)notice.textContent=''
            pair.disabled=false
          }
        }
        row.append(opposite,pair,notice)
      }
      if(auditLabel){const note=document.createElement('small');note.textContent=' · '+auditLabel;row.append(note)}
      const warningLabels={synthetic_pass:'合成データの PASS',noncurrent_pass:'現行版以外の PASS',
        command_unverified:'コマンド記録未照合',contradictory_run_verdicts:'同一 Run 内で PASS と FAIL が矛盾'}
      if(item.warnings?.length){
        const warning=document.createElement('small')
        warning.textContent=' · 要確認：'+item.warnings.map(w=>warningLabels[w]||w).join(' / ')
        row.append(warning)
      }
      if(item.status==='fail'){
        const note=document.createElement('small')
        note.textContent=item.provenance==='synthetic'?' · 合成データの FAIL 記録。':
          item.freshness==='current'?' · 現行版の FAIL 記録。原因は未確定。':
          ' · 旧版または未確認の FAIL 記録。現行版の失敗判定には使用しません。'
        row.append(note)
      }
      if(item.manifest){
        const details=document.createElement('details'), summary=document.createElement('summary')
        summary.textContent='実行条件・入力版';details.append(summary)
        const manifest=item.manifest, fields=document.createElement('dl')
        for(const [name,value] of Object.entries({Run:manifest.runId,Profile:manifest.profileId,Seed:manifest.seed,
          'ツール':manifest.tool,'出所':manifest.provenance,'原本成果物':manifest.artifacts,
          'コマンド原本':manifest.commandArtifactId,'開始':manifest.startedAt,'終了':manifest.endedAt,...manifest.inputs})){
          const term=document.createElement('dt'), definition=document.createElement('dd')
          term.textContent=name;definition.textContent=value==null?'未記録':typeof value==='object'?JSON.stringify(value):String(value);definition.style.overflowWrap='anywhere'
          fields.append(term,definition)
        }
        details.append(fields);row.append(details)
      }
      const artifact=db.get(item.artifactId)
      if(artifact?.kind==='Artifact'&&artifact.artifactKind==='log'&&/\.(log|txt|json|jsonl|csv|out)$/i.test(artifact.path)){
        const open=document.createElement('button');open.textContent='証跡原文 · '+artifact.path
        open.onclick=()=>{
          const s=item.span, valid=s&&[s.startLine,s.startColumn,s.endLine,s.endColumn].every(n=>Number.isSafeInteger(n)&&n>0)&&
            s.endLine<=artifact.lines&&(s.endLine>s.startLine||s.endLine===s.startLine&&s.endColumn>s.startColumn)
          artifactTabs.openFile(artifact.id,valid?s.startLine:1,valid?s:null)
        }
        row.append(' ',open)
      }
      container.append(row)
    }
    filter.onclick=()=>{
      loadCompareEvidence(container,pattern,checkpoint,0,dedicated,inline,statusFilter==='fail'?null:'fail')
    }
    if(data.total>20||start>0){
      for(const [label,next] of [['前へ',start?Math.max(0,start-20):-1],['次へ',start+20]]){
        const b=document.createElement('button')
        b.textContent=label;b.disabled=next<0||next>=data.total
        b.onclick=()=>loadCompareEvidence(container,pattern,checkpoint,next,dedicated,inline,statusFilter)
        container.append(b)
      }
    }
  }catch(error){if(!controller.signal.aborted)container.textContent=error.message}
}

// Keep the selected specification on the left while inspecting individual
// checkpoint evidence on the right. All statuses come from the evidence API.
function renderEvidencePane(list,owner){
  evidencePaneRequest?.abort()
  const pane=$('verification')
  pane.hidden=false;pane.classList.remove('code');pane.replaceChildren()
  const heading=document.createElement('h3');heading.textContent='チェックポイント実行証跡'
  pane.append(heading)
  if(!list.length){const note=document.createElement('p');note.textContent='この要求に検証パタンがありません。';pane.append(note);return}
  const pattern=list[itemPosition(list,selectedPattern)]||list[0]
  selectedPattern=pattern.id
  if(itemPosition(pattern.expected,selectedCheckpoint)<0)selectedCheckpoint=pattern.expected[0]?.id||null
  function picker(label,items,current,describe,change){
    const wrap=document.createElement('label'), select=document.createElement('select')
    wrap.textContent=label+' ';select.setAttribute('aria-label',label)
    const nav=document.createElement('span');nav.className='pattern-section-pages'
    const previous=document.createElement('button'), next=document.createElement('button'), count=document.createElement('small')
    previous.textContent='前へ';next.textContent='次へ'
    const index=itemPosition(items,current())
    let offset=index<0?0:Math.floor(index/20)*20
    function showPage(){
      const page=fieldPage(items,offset)
      offset=page.start;select.replaceChildren()
      if(!page.items.some(item=>item.id===current())){
        const placeholder=new Option('このページから選択','');placeholder.disabled=true;select.add(placeholder)
      }
      for(const item of page.items)select.add(new Option(describe(item),item.id))
      select.value=page.items.some(item=>item.id===current())?current():''
      previous.disabled=page.previous===null;next.disabled=page.next===null
      previous.onclick=()=>{offset=page.previous;showPage()}
      next.onclick=()=>{offset=page.next;showPage()}
      count.textContent=(page.start+1)+'–'+(page.start+page.items.length)+' / '+page.total
    }
    select.onchange=()=>{if(select.value&&current()!==select.value)change(select.value)}
    showPage();nav.append(previous,count,next);nav.hidden=items.length<=20
    wrap.append(select);pane.append(wrap,nav)
  }
  picker('検証パタン',list,()=>selectedPattern,p=>p.id+' · '+p.title,id=>{
    selectedPattern=id;selectedCheckpoint=null;preserveSpecScroll=true;render()
  })
  if(pattern.expected.length)picker('チェックポイント',pattern.expected,
    ()=>selectedCheckpoint,cp=>cp.id+' · '+cp.expected,id=>{selectedCheckpoint=id;preserveSpecScroll=true;render()})
  if(selectedCheckpoint){
    // Trace linkage and execution verdict are independent. Show neither as a
    // substitute for the other, even when there has been no verification run.
    const observation=document.createElement('p')
    observation.className='evidence-observation'
    observation.dataset.observedCheckpoint=selectedCheckpoint
    observation.append('観測リンク：')
    observation.insertAdjacentHTML('beforeend',fieldLinks(pattern,'observed',selectedCheckpoint))
    pane.append(observation)
  }
  const result=document.createElement('section');result.className='compare-evidence';pane.append(result)
  if(!selectedCheckpoint)result.textContent='チェックポイントが未定義です。'
  else loadCompareEvidence(result,pattern.id,selectedCheckpoint,0,true)
  const remote=remotePatterns.get(owner.id)
  if(remote&&remote.total>remote.ids.length){
    const nav=document.createElement('nav')
    for(const [label,start] of [['前のパタン',remote.offset-patternPageSize],['次のパタン',remote.offset+patternPageSize]]){
      const button=document.createElement('button');button.textContent=label;button.disabled=start<0||start>=remote.total
      button.onclick=async()=>{
        cancelEvidencePatternPage()
        const controller=evidencePatternRequest=new AbortController(), ticket=navigation
        const isCurrent=()=>evidencePatternRequest===controller&&!controller.signal.aborted&&
          navigation===ticket&&current.id===owner.id&&rightKind==='evidence'
        try{
          if(!await fetchPatternPage(owner.id,{start},controller.signal)||!isCurrent())return
          selectedPattern=null;selectedCheckpoint=null;preserveSpecScroll=true;render()
        }catch(error){if(isCurrent())$('notice').textContent=error.message}
        finally{if(evidencePatternRequest===controller)evidencePatternRequest=null}
      };nav.append(button)
    }
    pane.append(nav)
  }
}
async function loadCompareSource(container,anchor,nav,page=0,focus=null,slot='sva'){
  comparePreviews.get(slot)?.abort()
  const controller=new AbortController()
  comparePreviews.set(slot,controller)
  const label=slot==='sva'?'SVA':'刺激コード'
  const file=db.get(anchor.artifact)
  if(!file){
    nav.replaceChildren()
    container.setAttribute('aria-busy','false')
    container.textContent=label+'の原文を取得できません。'
    return
  }
  const span=focus?.span||anchor.snapshot.span
  const window=anchorPreviewWindow(span,page), first=window.first
  nav.replaceChildren();nav.hidden=!focus&&window.count<=1
  if(focus){
    const back=document.createElement('button')
    back.textContent='関連範囲に戻る'
    back.onclick=()=>loadCompareSource(container,anchor,nav,focus.origin,null,slot)
    nav.append(back)
  }
  for(const [label,index] of [['前へ',window.index-1],['次へ',window.index+1]]){
    const button=document.createElement('button')
    button.textContent=label;button.disabled=index<0||index>=window.count
    button.onclick=()=>loadCompareSource(container,anchor,nav,index,focus,slot)
    nav.append(button)
  }
  const position=document.createElement('small')
  if(!focus)nav.dataset.origin=String(window.index)
  position.textContent=(focus?'構文候補 · '+focus.label+' L'+span.startLine+':'+span.startColumn+' · ':'')+
    'L'+first+' · '+(window.index+1)+' / '+window.count
  nav.append(position)
  container.setAttribute('aria-busy','true')
  container.textContent=label+'原文を取得中…'
  try{
    let rows,truncated=null
    const url='/api/lines/'+file.id+'/'+file.hash+'/'+first
    rows=pages.get(url)
    if(!rows){
      const result=await sourceRows.read(url,controller.signal)
      rows=result.rows
      if(result.status===422||rows.some(row=>row.length>4096)){
        const query=new URLSearchParams({artifact:file.id,hash:file.hash,first:String(first)})
        const data=await sourcePreviews.read('/api/v1/source-preview?'+query,controller.signal)
        rows=data.rows;truncated=new Set(data.truncated)
      }else if(!controller.signal.aborted)pages.set(url,rows)
    }
    if(controller.signal.aborted)return
    const visible=rows.slice(0,12)
    const index=buildHighlightIndex(file.id,[{snapshot:{span}}])
    container.innerHTML=source(file.id,[],visible,first,index,new Set(),truncated,null,file.artifactKind)
    container.scrollTop=0
    container.scrollLeft=0
    if(focus){
      const row=container.querySelector('[data-source-line="'+Math.max(span.startLine,first)+'"]')
      const mark=row?.querySelector('mark')||row
      if(mark){
        const rect=mark.getBoundingClientRect(),bounds=container.getBoundingClientRect()
        container.scrollTop=Math.max(0,rect.top-bounds.top-24)
        container.scrollLeft=Math.max(0,rect.left-bounds.left-60)
      }
    }
  }catch(error){
    if(!controller.signal.aborted)container.textContent=error.message
  }finally{
    if(comparePreviews.get(slot)===controller){
      comparePreviews.delete(slot)
      container.setAttribute('aria-busy','false')
    }
  }
}
function mountStimulusPreview(links,field){
  const panel=document.createElement('section'),title=document.createElement('strong')
  const code=document.createElement('div'),nav=document.createElement('nav')
  const open=document.createElement('button'),close=document.createElement('button')
  panel.hidden=true
  code.className='compare-sva-code code'
  code.setAttribute('role','region')
  code.setAttribute('aria-label','刺激コード原文')
  nav.className='pattern-section-pages'
  open.textContent='テスト画面で開く'
  close.textContent='原文を閉じる'
  const inspect=document.createElement('button'),syntax=document.createElement('section')
  inspect.textContent='UVM の刺激・構成を確認'
  syntax.setAttribute('aria-live','polite')
  panel.append(title,code,nav,open,inspect,close,syntax)
  links.append(panel)
  let selected=null
  function dismiss(){
    comparePreviews.get('uvm-analysis')?.abort()
    comparePreviews.delete('uvm-analysis')
    syntax.replaceChildren()
    inspect.disabled=false
    comparePreviews.get('stimulus')?.abort()
    comparePreviews.delete('stimulus')
    panel.hidden=true
    selected?.removeAttribute('aria-current')
  }
  close.onclick=()=>{dismiss();selected?.focus({preventScroll:true})}
  field.addEventListener('click',event=>{
    if(event.target.closest('[data-field-page]')){dismiss();return}
    const button=event.target.closest('button[data-id]')
    if(!button)return
    const anchor=db.get(button.dataset.id),file=db.get(anchor?.artifact)
    if(!anchor?.valid||!['test','uvm'].includes(file?.artifactKind))return
    event.stopPropagation()
    dismiss()
    inspect.hidden=!/\.svh?$/i.test(file.path||'')
    inspect.onclick=async()=>{
      comparePreviews.get('uvm-analysis')?.abort()
      const controller=new AbortController()
      comparePreviews.set('uvm-analysis',controller)
      const {signal}=controller
      inspect.disabled=true
      try{
        const {inspectComparisonUvm}=await import('../features/verification-plan/compare-sva.mjs')
        if(!signal.aborted)await inspectComparisonUvm(syntax,anchor,snapshot,signal,(span,label)=>{
          if(signal.aborted||!syntax.isConnected)return
          loadCompareSource(code,anchor,nav,0,{span,label,origin:Number(nav.dataset.origin)||0},'stimulus')
        })
      }catch{
        if(!signal.aborted)syntax.textContent='UVM 解析画面を読み込めません。'
      }finally{if(!signal.aborted)inspect.disabled=false}
    }
    selected=button
    selected.setAttribute('aria-current','true')
    title.textContent=button.textContent+' · '+(file.path||file.id)+' · 実行未確認'
    open.dataset.id=anchor.id
    panel.hidden=false
    loadCompareSource(code,anchor,nav,0,null,'stimulus')
  })
}
compareToggle.onclick=()=>{
  comparePatterns=!comparePatterns
  if(comparePatterns)follow=true
  compareKey='';preserveSpecScroll=true;render()
}
function renderComparePatterns(r,allPatterns){
  const visible=comparePatterns&&rightKind==='rtl'
  compareToggle.hidden=rightKind!=='rtl'
  compareToggle.setAttribute('aria-pressed',String(comparePatterns))
  comparePanel.hidden=!visible
  if(!visible){compareSyntaxRequest?.abort();compareRequest?.abort();cancelComparePreviews();compareEvidenceRequest?.abort();return}
  if(compareOwner!==r.id){compareRequest?.abort();compareOwner=r.id;compareOffset=0}
  const remote=remotePatterns.get(r.id), total=remote?.total??allPatterns.length
  const offset=remote?.offset??compareOffset
  const page=remote?allPatterns:allPatterns.slice(offset,offset+patternPageSize)
  const selected=page.find(p=>p.id===selectedPattern)||page[0]
  const svaOffset=compareSvaOffsets.get(selected?.id+'/'+selectedCheckpoint)||0
  const svaPageKey=remoteFieldKey(selected?.id,'observed',selectedCheckpoint,svaOffset)
  const stimulusId=selected&&selected.id===selectedPattern?checkpointStimulusId(selected,selectedCheckpoint):null
  const stimulusOffset=stimulusId?fieldOffsets.get(fieldKey(selected.id,'stimulus',stimulusId))||0:0
  const stimulusKey=remoteFieldKey(selected?.id,'stimulus',stimulusId,stimulusOffset)
  const key=[r.id,graphRevision,pinned?.id||'',offset,page.map(p=>p.id).join(','),selected?.id,selectedCheckpoint,stimulusOffset,fieldPageCache.has(stimulusKey),fieldErrors.has(stimulusKey),svaOffset,fieldPageCache.has(svaPageKey),fieldErrors.has(svaPageKey)].join('|')
  if(key===compareKey)return
  compareSyntaxRequest?.abort()
  cancelComparePreviews()
  compareEvidenceRequest?.abort()
  const scroll=comparePanel.dataset.owner===r.id?comparePanel.scrollTop:0
  const contextOpen=comparePanel.dataset.owner===r.id&&!!comparePanel.querySelector('article details')?.open
  comparePanel.dataset.owner=r.id
  compareKey=key
  const heading=document.createElement('header'), title=document.createElement('strong')
  title.textContent='検証パタン · '+total+' 件'
  heading.append(title)
  const full=document.createElement('button')
  full.textContent='全パタンを開く'
  full.onclick=()=>{
    selectedPattern=selected?.id||null
    patternOffset=offset;rightKind='pattern';assertions=false;patternKey=null;preserveSpecScroll=true;render()
  }
  heading.append(full)
  comparePanel.replaceChildren(heading)
  if(pinned&&pinned.id!==r.id){
    const note=document.createElement('p')
    note.textContent='RTLは '+pinned.id+' に固定中。パタンは '+r.id+' の関連です。'
    comparePanel.append(note)
  }
  if(!selected){
    const empty=document.createElement('p')
    empty.textContent='関連する検証パタンはありません。'
    comparePanel.append(empty)
    return
  }
  const picker=document.createElement('select')
  picker.setAttribute('aria-label','併記する検証パタン')
  for(const p of page)picker.add(new Option(p.id+' · '+p.title,p.id))
  picker.value=selected.id
  picker.onchange=()=>{
    selectedPattern=picker.value;selectedCheckpoint=null
    preserveSpecScroll=true;render()
    comparePanel.querySelector('select[aria-label="併記する検証パタン"]')?.focus({preventScroll:true})
  }
  comparePanel.append(picker)
  if(total>patternPageSize){
    for(const [label,step] of [['前のページ',-1],['次のページ',1]]){
      const b=document.createElement('button'), start=offset+step*patternPageSize
      b.textContent=label;b.disabled=start<0||start>=total
      b.onclick=async()=>{
        compareRequest?.abort()
        const controller=compareRequest=new AbortController(), owner=r.id
        try{
          if(remote&&!await fetchPatternPage(owner,{start},controller.signal))return
          if(current.id!==owner||controller.signal.aborted)return
          compareOffset=start;selectedPattern=null;selectedCheckpoint=null
          compareKey='';preserveSpecScroll=true;render()
        }catch(error){if(error.name!=='AbortError')$('notice').textContent=error.message}
      }
      comparePanel.append(b)
    }
  }
  const body=document.createElement('article'), name=document.createElement('strong')
  name.textContent=selected.title
  body.append(name)
  const focus=selected.id+'|'+(selectedPattern===selected.id?selectedCheckpoint||'':'')
  if(focus!==compareCheckpointFocus){
    compareCheckpointFocus=focus
    const index=selectedPattern===selected.id?itemPosition(selected.expected,selectedCheckpoint):-1
    if(index>=0)compareSectionOffsets.set(selected.id+'/expected',Math.floor(index/20)*20)
  }
  function sectionPage(section,items){
    return fieldPage(items,compareSectionOffsets.get(selected.id+'/'+section)||0)
  }
  function sectionNav(parent,section,page){
    if(page.total<=20)return
    const nav=document.createElement('span');nav.className='pattern-section-pages';nav.dataset.section=section
    for(const [label,offset] of [['前へ',page.previous],['次へ',page.next]]){
      const b=document.createElement('button');b.textContent=label;b.disabled=offset===null
      b.onclick=()=>{
        const key=selected.id+'/'+section
        compareSectionOffsets.delete(key);compareSectionOffsets.set(key,offset)
        while(compareSectionOffsets.size>768)compareSectionOffsets.delete(compareSectionOffsets.keys().next().value)
        compareKey='';renderComparePatterns(r,allPatterns)
        const buttons=[...comparePanel.querySelectorAll('[data-section="'+section+'"] button:not(:disabled)')]
        ;(label==='次へ'?buttons.at(-1):buttons[0])?.focus({preventScroll:true})
      }
      nav.append(b)
    }
    const count=document.createElement('small')
    count.textContent=section+' '+(page.start+1)+'–'+(page.start+page.items.length)+' / '+page.total
    nav.append(count);parent.append(nav)
  }
  const context=document.createElement('details'), summary=document.createElement('summary')
  context.open=contextOpen
  summary.textContent='前提・刺激 · '+selected.method
  context.append(summary)
  for(const [label,section,items] of [['前提','preconditions',selected.preconditions],['刺激','stimulus',selected.stimulus]]){
    const page=sectionPage(section,items)
    for(const item of page.items){
      const p=document.createElement('p')
      p.textContent=label+' '+(item.text||item.action||'')
      context.append(p)
    }
    sectionNav(context,section,page)
  }
  body.append(context)
  let selectedRow=null
  const expectedPage=sectionPage('expected',selected.expected)
  for(const cp of expectedPage.items){
    const row=document.createElement('div'), pick=document.createElement('button'), description=document.createElement('span')
    row.className='compare-check'
    if(selectedPattern===selected.id&&selectedCheckpoint===cp.id)selectedRow=row
    pick.textContent=cp.id
    pick.dataset.compareCp=cp.id
    pick.setAttribute('aria-pressed',String(selectedPattern===selected.id&&selectedCheckpoint===cp.id))
    pick.onclick=()=>{
      selectedPattern=selected.id;selectedCheckpoint=cp.id
      if(!refreshRtlComparisonSelection(r,allPatterns)){preserveSpecScroll=true;render()}
      ;[...comparePanel.querySelectorAll('[data-compare-cp]')].find(b=>b.dataset.compareCp===cp.id)?.focus({preventScroll:true})
    }
    const stimulus=stimulusForCheckpoint(selected,cp)
    description.textContent=(stimulus?stimulus.id+' · '+stimulus.action+' · '+stimulusTiming(stimulus):
      '刺激参照を解決できません')+' → '+cp.expected+' · '+cp.timing+' · '+cp.observables.join(', ')
    row.append(pick,description);body.append(row)
  }
  sectionNav(body,'expected',expectedPage)
  if(selectedPattern===selected.id&&selectedCheckpoint){
    const deferred=deferredPatterns.has(selected.id)
    if(stimulusId){
      const links=document.createElement('div')
      links.className='compare-stimulus'
      links.textContent='刺激 '+stimulusId+' · '
      const field=document.createElement('span')
      field.innerHTML=fieldLinks(selected,'stimulus',stimulusId)
      if(!field.textContent)field.textContent='刺激コードの関連付けなし'
      links.append(field)
      mountStimulusPreview(links,field)
      body.append(links)
    }
    let items, total, start
    if(deferred){
      total=deferredPatterns.get(selected.id).get('observed/'+selectedCheckpoint)?.total||0
      start=svaOffset
      if(total&&!fieldPageCache.has(svaPageKey))ensureRemoteField(selected.id,'observed',selectedCheckpoint,start)
      items=(fieldPageCache.get(svaPageKey)?.items||[]).filter(
        item=>item.anchor.valid&&db.get(item.anchor.artifact)?.artifactKind==='sva')
    }else{
      const approvedIds=new Set(approvedChecks(selected,selectedCheckpoint,['sva']).map(a=>a.id))
      const anchors=anchorsOfKind(sva(selected,selectedCheckpoint),['sva']).filter(a=>a.valid)
        .sort((a,b)=>Number(approvedIds.has(b.id))-Number(approvedIds.has(a.id))||compareSourceAnchors(a,b))
      total=anchors.length;start=svaOffset
      items=anchors.slice(start,start+20).map(anchor=>({anchor,approved:approvedIds.has(anchor.id)}))
    }
    const preview=document.createElement('div')
    preview.className='compare-sva'
    const evidence=document.createElement('div')
    evidence.className='compare-evidence'
    preview.append(evidence)
    loadCompareEvidence(evidence,selected.id,selectedCheckpoint)
    const label=document.createElement('strong')
    label.textContent=deferred?'対応SVA · 観測リンク '+total+' 件から表示':'対応SVA · '+total+' 範囲'
    preview.append(label)
    if(items.length){
      const picker=document.createElement('select'), code=document.createElement('div'), nav=document.createElement('nav')
      nav.className='pattern-section-pages'
      const selectionKey=selected.id+'/'+selectedCheckpoint+'/'+start
      picker.setAttribute('aria-label','対応SVAの範囲')
      for(const [i,{anchor:a,approved}] of items.entries()){
        const file=db.get(a.artifact)
        picker.add(new Option((approved?'承認 · ':'未承認候補 · ')+
          (file?.path||a.artifact)+' · L'+line(a),String(i)))
      }
      code.className='compare-sva-code code'
      code.setAttribute('role','region')
      code.setAttribute('aria-label','対応SVA原文')
      const previous=compareSvaSelections.get(selectionKey)
      const index=items.findIndex(item=>item.anchor.id===previous)
      picker.value=String(Math.max(0,index))
      picker.onchange=()=>{
        const anchor=items[Number(picker.value)].anchor
        compareSvaSelections.delete(selectionKey);compareSvaSelections.set(selectionKey,anchor.id)
        while(compareSvaSelections.size>256)compareSvaSelections.delete(compareSvaSelections.keys().next().value)
        loadCompareSource(code,anchor,nav)
      }
      const inspect=document.createElement('button'),syntax=document.createElement('section')
      inspect.textContent='SVA 構文・実行統計を確認'
      syntax.setAttribute('aria-live','polite')
      inspect.onclick=async()=>{
        compareSyntaxRequest?.abort()
        const signal=(compareSyntaxRequest=new AbortController()).signal
        const anchor=items[Number(picker.value)].anchor
        inspect.disabled=true
        try{
          const {inspectComparisonSva}=await import('../features/verification-plan/compare-sva.mjs')
          if(!signal.aborted)await inspectComparisonSva(syntax,anchor,snapshot,signal,fetch,(span,label)=>{
            if(signal.aborted||!syntax.isConnected)return
            loadCompareSource(code,anchor,nav,0,{span,label,origin:Number(nav.dataset.origin)||0})
          })
        }catch{
          if(!signal.aborted)syntax.textContent='SVA 解析画面を読み込めません。'
        }finally{if(!signal.aborted)inspect.disabled=false}
      }
      picker.addEventListener('change',()=>{compareSyntaxRequest?.abort();syntax.replaceChildren();inspect.disabled=false})
      preview.append(picker,code,nav,inspect,syntax)
      loadCompareSource(code,items[Math.max(0,index)].anchor,nav)
    }else{
      const empty=document.createElement('p')
      empty.textContent=deferred&&total&&!fieldPageCache.has(svaPageKey)?
        (fieldErrors.has(svaPageKey)?'リンクを取得できません。':'リンクを取得中…'):
        'このページに有効なSVAリンクはありません。'
      preview.append(empty)
      if(deferred&&fieldErrors.has(svaPageKey)){
        const retry=document.createElement('button')
        retry.textContent='再試行'
        retry.onclick=()=>{
          fieldErrors.delete(svaPageKey)
          ensureRemoteField(selected.id,'observed',selectedCheckpoint,svaOffset)
          compareKey='';renderComparePatterns(r,allPatterns)
        }
        preview.append(retry)
      }
    }
    if(total>20){
      const nav=document.createElement('span')
      nav.className='pattern-section-pages';nav.dataset.section='compare-sva'
      for(const [label,offset] of [['前へ',start-20],['次へ',start+20]]){
        const button=document.createElement('button')
        button.textContent=label;button.disabled=offset<0||offset>=total
        button.onclick=()=>{
          const key=selected.id+'/'+selectedCheckpoint
          compareSvaOffsets.delete(key);compareSvaOffsets.set(key,offset)
          while(compareSvaOffsets.size>256)compareSvaOffsets.delete(compareSvaOffsets.keys().next().value)
          compareKey='';renderComparePatterns(r,allPatterns)
          const buttons=[...comparePanel.querySelectorAll('[data-section="compare-sva"] button:not(:disabled)')]
          ;(label==='次へ'?buttons.at(-1):buttons[0])?.focus({preventScroll:true})
        }
        nav.append(button)
      }
      const count=document.createElement('small')
      count.textContent=(start+1)+'–'+Math.min(start+20,total)+' / '+total
      nav.append(count);preview.append(nav)
    }
    if(selectedRow)selectedRow.after(preview)
    else body.append(preview)
  }
  const svaButton=document.createElement('button')
  svaButton.textContent='選択した期待結果のSVAを表示'
  svaButton.onclick=()=>{
    selectedPattern=selected.id
    selectedCheckpoint=selectedCheckpoint||selected.expected[0]?.id||null
    rightKind='sva';follow=true;assertions=true;preserveSpecScroll=true;render()
  }
  body.append(svaButton);comparePanel.append(body)
  comparePanel.scrollTop=scroll
}
// Checkpoint selection in the RTL comparison does not change either source
// pane. Update the dependent controls without remounting the source windows.
function refreshRtlComparisonSelection(r,ps){
  if(!comparePatterns||rightKind!=='rtl'||current!==r||leftPattern||leftRtlFollow||
     specTabs.current||artifactTabs.current||restoring)return false
  // A checkpoint click supersedes a pending related-range jump just as a
  // full render does. Its late response must not replace this selection.
  relatedNavigation?.abort()
  recordView(undefined)
  updateSelectionDock(r,ps)
  renderComparePatterns(r,ps)
  workGuide.update(r.id,rightKind,selectedPattern,selectedCheckpoint,guideReady,
    !$('candidate-preview').hidden&&!candidatePreview)
  return true
}
function updateSelectionDock(r,ps){
  const observedPattern=selectedCheckpoint&&ps.find(p=>p.id===selectedPattern&&
    itemPosition(p.expected,selectedCheckpoint)>=0)
  const observedCount=observedPattern&&(deferredPatterns.has(observedPattern.id)?
    deferredPatterns.get(observedPattern.id).get('observed/'+selectedCheckpoint)?.total??0:
    sva(observedPattern,selectedCheckpoint).length)
  traceDock(r,observedPattern?{owner:r.id,pattern:observedPattern.id,checkpoint:selectedCheckpoint,
    observation:observedCount?'観測リンクあり（承認状態は検証パタンで確認）':'観測リンクなし'}:null)
  graphSync(r).catch(error=>{$('notice').textContent='関係グラフを読み込めませんでした。';console.error(error)})
}
const pendingFocus=new Set()
let rendering=false
const deferredTopology=createDeferredTopology($('topology'),error=>{
  $('notice').textContent='階層図を読み込めませんでした。再度開いてください。';console.error(error)
})
let interfaceComponents=null
let preserveSpecScroll=false
let preserveRightScroll=false
let preserveRTLScroll=false
function queueFocus(id){
  if(rendering)pendingFocus.add(id)
  else focusLine(id)
}
function focusLine(id,index=0){
  const pane=$(id), target=pane.querySelectorAll('.selected,.active')[index]
  if(!target)return
  if(sourceContext&&target.classList.contains('row')&&contextKinds.has(mounted.get(id)?.file.artifactKind)){
    const owner=current?.id
    centerPane(pane,target,pane.firstElementChild?.classList.contains('paging'),
      ()=>current?.id===owner&&pane.contains(target),sourceContext)
    return
  }
  const box=target.getBoundingClientRect(),view=pane.getBoundingClientRect()
  if(box.top<view.top+12||box.bottom>view.bottom-12)pane.scrollTop+=box.top-view.top-view.height*.33
  const mark=target.querySelector('mark')
  if(mark){
    const rect=mark.getBoundingClientRect()
    pane.scrollLeft+=focusHorizontalDelta(rect,view)
  }
}
let patternKey, patternScroll=0, lastPattern, patternOffset=0, patternOwner=null
const patternPageSize=20
let patternListRatio=35
function patternWorkspace(list,offset){
  const remote=remotePatterns.get(current.id), total=remote?.total??list.length
  const items=remote?list:list.slice(offset,offset+patternPageSize)
  if(!items.length)return '<article>直接リンクなし。子要求を選択してください。</article>'
  const selected=items.find(p=>p.id===selectedPattern)||items[0]
  const nav=total>patternPageSize?'<nav class="pattern-pages"><button data-pattern-page="-1" '+(offset===0?'disabled':'')+'>前へ</button><small>'+(offset+1)+'–'+Math.min(offset+patternPageSize,total)+' / '+total+'</small><button data-pattern-page="1" '+(offset+patternPageSize>=total?'disabled':'')+'>次へ</button></nav>':''
  return '<div class="pattern-workspace"><div class="pattern-index">'+nav+
    '<table data-grid-label="検証パタン一覧" data-grid-rows="'+items.length+'"><thead><tr><th>パタン ID</th><th>検証観点</th><th>手法</th></tr></thead><tbody>'+
    items.map(p=>'<tr class="'+(p.id===selected.id?'selected':'')+'"><td><button data-id="'+esc(p.id)+'" aria-current="'+(p.id===selected.id?'true':'false')+'">'+esc(p.id)+'</button></td><td>'+esc(p.title)+'</td><td>'+esc(p.method)+'</td></tr>').join('')+
    '</tbody></table></div><div class="pattern-divider" role="separator" tabindex="0" aria-label="検証一覧の高さ" aria-orientation="horizontal" aria-valuemin="15" aria-valuemax="70" aria-valuenow="'+patternListRatio+'"></div>'+
    '<div class="pattern-detail" data-pattern-id="'+esc(selected.id)+'">'+pattern(selected)+'</div></div>'
}
function setPatternRatio(workspace,value){
  patternListRatio=Math.max(15,Math.min(70,Math.round(value)))
  workspace.style.setProperty('--pattern-list-height',patternListRatio+'%')
  const divider=workspace.querySelector('.pattern-divider')
  divider.setAttribute('aria-valuenow',patternListRatio)
  divider.setAttribute('aria-valuetext','一覧 '+patternListRatio+'%')
}
document.addEventListener('pointerdown',e=>{
  const divider=e.target.closest('.pattern-divider')
  if(!divider)return
  divider.setPointerCapture(e.pointerId)
  e.preventDefault()
})
document.addEventListener('pointermove',e=>{
  const divider=e.target.closest('.pattern-divider')
  if(!divider?.hasPointerCapture(e.pointerId))return
  const workspace=divider.parentElement, rect=workspace.getBoundingClientRect()
  if(rect.height)setPatternRatio(workspace,(e.clientY-rect.top)/rect.height*100)
})
document.addEventListener('keydown',e=>{
  const divider=e.target.closest('.pattern-divider')
  if(!divider||!['ArrowUp','ArrowDown','Home','End'].includes(e.key))return
  e.preventDefault()
  setPatternRatio(divider.parentElement,e.key==='Home'?15:e.key==='End'?70:patternListRatio+(e.key==='ArrowUp'?-5:5))
})
function patternPage(list,offset){
  const remote=remotePatterns.get(current.id), total=remote?.total??list.length
  const items=(remote?list:list.slice(offset,offset+patternPageSize)).map(pattern).join('')
  if(total<=patternPageSize)return items
  const nav='<nav class="pattern-pages"><button data-pattern-page="-1" '+(offset===0?'disabled':'')+'>前へ</button><small>'+
    (offset+1)+'–'+Math.min(offset+patternPageSize,total)+' / '+total+'</small><button data-pattern-page="1" '+
    (offset+patternPageSize>=total?'disabled':'')+'>次へ</button></nav>'
  return nav+items+nav
}
for(const [i,h] of [...document.querySelectorAll('#workspace>section>h2')].entries()){
  const b=document.createElement('button')
  b.type='button';b.dataset.maxPane=i===0?'spec':'right'
  b.textContent='最大化';b.title=i===0?'仕様ペインを最大化':'比較ペインを最大化'
  b.onclick=()=>{maxPane=maxPane===b.dataset.maxPane?null:b.dataset.maxPane;render()}
  h.append(b)
}
const tabOptions={files,snapshot,searchWorker:worker,firstLine:id=>mounted.get(id)?.first,cancel:cancelSourceLoad,
  onPreview:warmPickerFile}
const artifactTabs=setupArtifactTabs({...tabOptions,onChange:tab=>{
  if(tab){rightKind=tab.kind;assertions=tab.kind==='sva'}
  artifactTabs.invalidate()
  workGuide.capture()
  render()
}})
const specTabs=setupArtifactTabs({...tabOptions,side:'left',onChange:tab=>{
  if(tab){raw=true;leftPattern=false;leftRtlFollow=false;leftRtlAnchor=null;leftRtlRanges=[];leftRtlPreviewOwner=null}
  specTabs.invalidate()
  workGuide.capture()
  render()
}})
const specFilesButton=document.createElement('button')
specFilesButton.textContent='関連仕様ファイル'
specFilesButton.hidden=true
$('spec-tabs').before(specFilesButton)
setupSpecFiles({button:specFilesButton,endpoint:browse+'source-files/',locationsEndpoint:browse+'source-locations/',
  unresolvedEndpoint:browse+'trace-dock-sources/',
  getOwner:()=>current?.id,request:fetch,
  choose:(owner,file,anchor)=>{
    if(current?.id!==owner)return
    selectedSpecFile={owner,id:file.id,firstLine:file.firstLine}
    preserveSpecScroll=false
    render(anchor)
  }})
const stopLeftRtlPreview=document.createElement('button')
stopLeftRtlPreview.textContent='候補表示を終了'
stopLeftRtlPreview.hidden=true
$('left-label').after(stopLeftRtlPreview)
stopLeftRtlPreview.onclick=()=>{leftRtlPreviewOwner=null;leftRtlAnchor=null;leftRtlJumpId=null;render()}
if(['reload','back_forward'].includes(performance.getEntriesByType('navigation')[0]?.type)){
  const resumed=workGuide.resumeTabs()
  const right=artifactTabs.restore(resumed?resumed.right??null:undefined), left=specTabs.restore(resumed?resumed.left??null:undefined)
  for(const [id,p] of Object.entries(reloadPositions||{})){
    if(!p.art)continue
    const position={art:p.art,hash:p.hash,line:p.line,scroll:[p.x,p.offset]}
    artifactTabs.restorePosition(position);specTabs.restorePosition(position)
  }
  if(right){rightKind=right.kind;assertions=right.kind==='sva'}
  if(left)raw=true
}
window.addEventListener('pagehide',()=>{artifactTabs.save();specTabs.save()})
const inspectorToggle=document.createElement('button')
inspectorToggle.id='inspector-toggle'
inspectorToggle.textContent='Inspector'
$('navigator-toggle').after(inspectorToggle)
const traceListToggle=document.createElement('button')
traceListToggle.id='trace-list-toggle'
traceListToggle.textContent='省略された関連を一覧で確認'
traceListToggle.hidden=true
inspectorToggle.after(traceListToggle)
window.addEventListener('sael:trace-overflow',event=>{traceListToggle.hidden=!event.detail})
function openTraceList(){
  const body=$('trace-dock-body')
  if(body.hidden)$('trace-dock').querySelector('[data-trace-toggle]').click()
  $('dock-links-tab').click()
  $('dock-links-tab').focus({preventScroll:true})
  $('trace-dock').scrollIntoView({block:'nearest'})
}
traceListToggle.onclick=openTraceList
const inspectorOptions={
  file:id=>db.get(id),
  openSource:(item,requirementId)=>window.dispatchEvent(new CustomEvent('sael:source-jump',{
    detail:{artifact:item.artifactId,span:item.span,search:true,relatedIds:[requirementId]}})),
  checkSource:async(id,signal)=>{
    const params=new URLSearchParams({snapshot:snapshot.snapshotId,requirement:id})
    const response=await fetch('/api/v1/requirement-source-check?'+params,{
      headers:{'X-SAEL-Session':snapshot.session||''},signal})
    const result=await response.json()
    if(!response.ok)throw Error(result.message||'原文を照合できません。')
    if(result.snapshotId!==snapshot.snapshotId||result.data.requirementId!==id)
      throw Error('要求または版が変わりました。')
    return result.data
  },
  openAnchor:anchor=>{
    const kind=db.get(anchor.artifact)?.artifactKind
    if(kind==='rtl')rightKind='rtl'
    else if(['sva','checker','coverage'].includes(kind))rightKind='sva'
    else if(['test','uvm'].includes(kind))rightKind='test'
    preserveSpecScroll=true;render(anchor)
  },
  openAll:openTraceList
}
let inspectorView=null, inspectorContext=null
inspectorToggle.setAttribute('aria-expanded','false')
const ensureInspector=createLazyFeature(async()=>{
  const {setupInspector}=await import('../components/inspector.mjs')
  inspectorView=setupInspector(inspectorToggle,$('workspace'),inspectorOptions)
  if(inspectorContext)inspectorView.update(...inspectorContext)
})
bindLazyButton(inspectorToggle,ensureInspector,error=>{
  $('notice').textContent='Inspector を読み込めませんでした。再試行できます。';console.error(error)
})
const inspector={update(...context){inspectorContext=context;inspectorView?.update(...context)}}
const aiDockToggle=document.createElement('button')
aiDockToggle.id='ai-dock-toggle';aiDockToggle.textContent='AI判断'
inspectorToggle.after(aiDockToggle)
aiDockToggle.setAttribute('aria-expanded','false')
let aiDockView=null, aiDockOwner=null
const pendingAiReviews=[]
const ensureAiDock=createLazyFeature(async()=>{
  const {setupAiReviewDock}=await import('../features/ai-review/ai-review-dock.mjs')
  window.removeEventListener('sael:ai-review',queueAiReview)
  aiDockView=setupAiReviewDock(aiDockToggle,$('workspace'),{snapshot,openEvidence:(finding,result)=>{
    const file=db.get(finding.artifactId)
    if(result.snapshotId!==snapshot.snapshotId||result.profileId!==snapshot.profileId||
       !file||!validSourceJumpSpan(finding.span,file.lines)){
      $('notice').textContent='現在の版で AI 根拠の範囲を解決できません。';return
    }
    window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact:file.id,hash:file.hash,
      span:finding.span,search:true,relatedIds:[result.requirementId]}}))
  }})
  if(aiDockOwner)aiDockView.update(aiDockOwner)
  for(const detail of pendingAiReviews.splice(0))
    window.dispatchEvent(new CustomEvent('sael:ai-review',{detail}))
})
function queueAiReview(event){
  const detail=event.detail
  if(!detail||detail.snapshotId!==snapshot.snapshotId||detail.profileId!==snapshot.profileId||!detail.requirementId)return
  pendingAiReviews.push(detail)
  if(pendingAiReviews.length>20)pendingAiReviews.shift()
  ensureAiDock().catch(error=>{
    $('notice').textContent='AI判断パネルを読み込めませんでした。再試行できます。';console.error(error)
  })
}
window.addEventListener('sael:ai-review',queueAiReview)
bindLazyButton(aiDockToggle,ensureAiDock,error=>{
  $('notice').textContent='AI判断パネルを読み込めませんでした。再試行できます。';console.error(error)
})
const aiDock={update(id){aiDockOwner=id;aiDockView?.update(id)}}
function render(jump){
  // Automatic reveal respects the pane's current follow and pin controls.
  // An explicit source jump remains available even when automatic follow is off.
  selectionContext.paneView('spec',{follow:true,pinned:false})
  selectionContext.paneView('rtl',{follow,pinned:!!pinned})
  selectionContext.paneView('verification',{follow,pinned:false})
  $('rtl-sync-mode').value=follow?'S02':selectionSync?'S01':'S05'
  $('rtl-sync-mode').disabled=!!pinned
  $('spec-anchor-status').hidden=true
  if(selectedSpecFile?.owner!==current?.id)selectedSpecFile=null
  if(jump?.artifact&&db.get(jump.artifact)?.artifactKind==='spec')
    selectedSpecFile={owner:current.id,id:jump.artifact,firstLine:line(jump),anchor:jump}
  if(leftPattern){leftRtlFollow=false;leftRtlAnchor=null;leftRtlPreviewOwner=null}
  $('compare-preset').value=comparisonPreset(leftPattern,rightKind,!!specTabs.current||leftRtlFollow,
    leftRtlFollow?'rtl':specTabs.current?.kind)
  if(threePane&&(rightKind!=='rtl'||leftPattern||leftRtlFollow||specTabs.current||!raw))setThreePane(false,false)
  cancelEvidencePatternPage()
  if(rightKind!=='evidence'){evidencePaneRequest?.abort();evidencePaneRequest=null}
  const previewOwner=candidatePreviewOwner(rightKind,current.id,pinned?.id,selectedPattern,selectedCheckpoint)
  if(candidateOwner!==null&&candidateOwner!==previewOwner)candidatePreview=false
  candidateOwner=previewOwner
  // Any new view supersedes an in-flight related-range request.
  relatedNavigation?.abort()
  if(jump?.artifact){
    if(db.get(jump.artifact)?.artifactKind==='spec'){specTabs.follow();specTabs.invalidate()}
    else{artifactTabs.follow();artifactTabs.invalidate()}
  }
  rendering=true
  const specScroll=preserveSpecScroll?[$('spec').scrollLeft,$('spec').scrollTop]:null
  const rightScroll=preserveRightScroll?[$('verification').scrollLeft,$('verification').scrollTop]:null
  const rtlScroll=preserveRTLScroll&&(!snapshot.windowed||loaded.has(current.id))?[$('rtl').scrollLeft,$('rtl').scrollTop]:null
  const jumpKind=db.get(jump?.artifact)?.artifactKind
  const jumpSpec=jumpKind==='spec'
  const jumpRTL=['rtl','test','uvm'].includes(jumpKind)
  const jumpSVA=['sva','checker','coverage'].includes(jumpKind)
  if(jumpRTL||jumpSVA)candidatePreview=false
  const r=current, code=pinned||r, impact=implementation(code)
  if(jumpKind==='rtl')explicitRTL={owner:code.id,anchor:jump}
  if(explicitRTL?.owner!==code.id)explicitRTL=null
  if(['test','uvm'].includes(jumpKind))explicitTest={owner:r.id,anchor:jump}
  if(explicitTest?.owner!==r.id)explicitTest=null
  const shownImpact=code===r?impact:implementation(r), ps=patterns(r)
  if(leftRtlPreviewOwner&&(leftRtlPreviewOwner!==r.id||shownImpact.followAnchor)){
    leftRtlPreviewOwner=null;leftRtlAnchor=null;leftRtlRanges=[];leftRtlJumpId=null
  }
  if(leftRtlFollow&&(follow||!leftRtlAnchor||leftRtlPreviewOwner===r.id)){
    const preview=leftRtlPreviewOwner===r.id&&!shownImpact.followAnchor
    leftRtlAnchor=(preview?shownImpact.previewAnchor:shownImpact.followAnchor)||null
    leftRtlRanges=(preview?shownImpact.previewRanges:shownImpact.followRanges)||emptyRanges
  }
  stopLeftRtlPreview.hidden=!(leftRtlFollow&&leftRtlPreviewOwner===r.id&&!shownImpact.followAnchor)
  inspector.update(r,shownImpact,jump,JSON.stringify([snapshot.projectId,snapshot.snapshotId,snapshot.profileId,snapshot.session]),ps)
  aiDock.update(r.id)
  window.dispatchEvent(new Event('sael:work-context-change'))
  const stepper=$('related-stepper')
  stepper.hidden=!['rtl','sva','test'].includes(rightKind)
  for(const button of stepper.querySelectorAll('button')){
    button.disabled=rightKind==='rtl'&&!(impact.targetCount??impact.targets.length)
  }
  $('relation-map').onclick=()=>{
    // Include child requirements already present in the index, with their
    // ownership visible on each card. Bound traversal for large hierarchies.
    const owners=[r.id], visited=new Set(owners)
    for(let i=0;i<owners.length&&i<128;i++){
      const owner=owners[i]
      for(const child of children.get(owner)||[]){
        if(owners.length>=128)break
        if(!visited.has(child)){visited.add(child);owners.push(child)}
      }
    }
    const fetchTargets=shownImpact.remoteId?async start=>{
      const offset=Math.floor(start/100)*100
      const response=await fetch(browse+'impact/'+shownImpact.remoteId+'?start='+offset)
      if(!response.ok)throw Error('関連範囲を取得できません。要求を再表示してください。')
      const page=await response.json()
      return {targets:page.targets,offset}
    }:null
    const fetchPatterns=async(owner,start)=>{
      const offset=Math.floor(start/20)*20
      if(!snapshot.windowed){
        const all=patterns({id:owner})
        return {owner,offset,total:all.length,items:all.slice(offset,offset+20)}
      }
      const response=await fetch(browse+'pattern-page/'+owner+'?'+new URLSearchParams({start:String(offset),compact:'1'}))
      if(!response.ok)throw Error('検証パタンを取得できません。')
      const page=await response.json()
      hydrateWindow(page)
      return {owner,offset:page.offset,total:page.total,items:page.ids.map(id=>db.get(id)).filter(Boolean)}
    }
    const fetchChecks=async(pattern,field,start)=>{
      const response=await fetch(browse+'pattern-field/'+pattern+'?'+new URLSearchParams({kind:'observed',field,start:String(start)}))
      if(!response.ok)throw Error('観測範囲を取得できません。')
      const page=await response.json()
      return {total:page.total,items:page.items.slice(0,10).filter(item=>item.anchor?.valid)
        .map(item=>({...item.anchor,linkApproved:item.approved}))}
    }
    ensureRelationMap().then(openRelationMap=>{
    if(current?.id!==r.id)return
    openRelationMap({requirement:r,impact:shownImpact,patterns:[],fetchTargets,fetchPatterns,fetchChecks,
    patternOwners:owners.map(id=>db.get(id)||known.get(id)||{id}),
    observed:previewObserved,file:id=>db.get(id),select:async(id,owner)=>{
      if(owner&&owner!==current.id){
        const entity=db.get(owner)||known.get(owner)
        if(!entity)return
        choose(entity)
        if(snapshot.windowed){
          const controller=relationMapSelection=new AbortController(), intent=navigation
          try{
            if(!loaded.has(owner))await fetchWindow(owner,controller.signal)
            if(controller.signal.aborted||intent!==navigation)return
            if(remotePatterns.has(owner)&&!remotePatterns.get(owner).ids.includes(id)&&
               !await fetchPatternPage(owner,{pattern:id},controller.signal))return
          }catch{
            if(!controller.signal.aborted&&intent===navigation)$('notice').textContent='検証パタンを取得できません。'
            return
          }finally{if(relationMapSelection===controller)relationMapSelection=null}
          if(controller.signal.aborted||intent!==navigation)return
          if(current.id!==owner)return
        }
      }
      const proxy=document.createElement('button')
      proxy.dataset.id=id;proxy.hidden=true;document.body.append(proxy);proxy.click();proxy.remove()
    }})
    }).catch(error=>{$('notice').textContent='関連マップを読み込めませんでした。再試行できます。';console.error(error)})
  }
  if(!ps.some(p=>p.id===selectedPattern)){selectedPattern=null;selectedCheckpoint=null}
  if(rightKind==='pattern'&&!leftPattern&&!matrixGap&&!selectedPattern&&ps.length){
    const initial=remotePatterns.has(r.id)?ps[0]:ps[patternOwner===r.id?patternOffset:0]||ps[0]
    selectedPattern=initial.id
    selectedCheckpoint=null
  }
  const chosenPattern=ps.find(p=>p.id===selectedPattern)
  if(chosenPattern&&selectedCheckpoint&&itemPosition(chosenPattern.expected,selectedCheckpoint)<0)selectedCheckpoint=null
  // Resolve the initial comparison selection before recording history and updating the dock.
  if(threePane&&comparePatterns&&rightKind==='rtl'&&!selectedCheckpoint){
    const first=remotePatterns.has(r.id)?ps[0]:ps[compareOffset]
    const displayed=chosenPattern?(remotePatterns.has(r.id)||
      ps.slice(compareOffset,compareOffset+patternPageSize).includes(chosenPattern)?chosenPattern:null):first
    const initial=initialComparisonCheckpoint(displayed,selectedPattern,selectedCheckpoint)
    if(initial){
      selectedPattern=initial.pattern;selectedCheckpoint=initial.checkpoint
    }
  }
  if(patternOwner!==r.id)patternOffset=0
  patternOwner=r.id
  const remotePattern=remotePatterns.get(r.id)
  patternOffset=remotePattern?remotePattern.offset:Math.min(patternOffset,Math.max(0,Math.ceil(ps.length/patternPageSize)-1)*patternPageSize)
  const visiblePatterns=remotePattern?ps:ps.slice(patternOffset,patternOffset+patternPageSize)
  // Allow the two verification panes of one requirement to share in-flight
  // work across tab switches. Retire requests when the requirement changes.
  for(const [key,controller] of verificationRequests){
    if(key===r.id||key==='tests:'+r.id)continue
    controller.abort()
    verificationRequests.delete(key)
  }
  for(const key of verificationFailures)if(key!==r.id&&key!=='tests:'+r.id)verificationFailures.delete(key)
  const remoteVerification=remotePattern&&!chosenPattern?verificationRanges.get(r.id):null
  if(remotePattern&&!chosenPattern&&rightKind==='sva'&&!remoteVerification)requestVerificationRanges(r.id)
  const remoteTests=remotePattern&&!chosenPattern?verificationRanges.get('tests:'+r.id):null
  if(remotePattern&&!chosenPattern&&rightKind==='test'&&follow&&!remoteTests)
    requestVerificationRanges(r.id,'tests')
  const cs=rightKind==='sva'&&follow?(chosenPattern?approvedChecks(chosenPattern,selectedCheckpoint):
    remotePattern?(remoteVerification?.followActive||[]):visiblePatterns.flatMap(p=>approvedChecks(p))):[]
  const partialSva=chosenPattern?deferredPatterns.has(chosenPattern.id):
    visiblePatterns.some(p=>deferredPatterns.has(p.id))
  if(reqs.length>100)ensureJumpOption(r)
  $('jump').value=r.id
  recordView(jump)
  $('summary').innerHTML=button('requirement',short(r)+'　'+r.title)+button('implementation','RTL　'+(impact.activeCount??impact.active.length)+' 範囲')+
    button('test','検証　'+(remotePattern?.total??ps.length)+' 件')+button('assert',rightKind==='sva'&&follow?'SVA　'+
      (partialSva?'取得済み ':'承認 ')+(remoteVerification?.followCount??cs.length)+' 箇所':'SVA　表示')
  $('follow').classList.toggle('on',follow)
  $('follow').setAttribute('aria-pressed',String(follow))
  $('follow').textContent=follow?'承認リンク追従 ON':'承認リンクを追従'
  $('pin').classList.toggle('on',!!pinned)
  $('fixed').textContent=pinned?'固定 '+short(code):''
  $('source').textContent=raw?'要求一覧':'原文'
  $('source-format').hidden=!raw
  $('source-format').textContent=formattedMarkdown?'Markdown 原文':'整形表示'
  $('left-pattern').setAttribute('aria-pressed',String(leftPattern))
  $('left-pattern').textContent=leftPattern?'仕様に戻す':'検証パタン'
  document.querySelector('#pane-switch [data-pane="spec"]').textContent=leftPattern?'検証パタン':'仕様'
  document.querySelector('[data-search-pane="spec"]').hidden=leftPattern
  $('source').hidden=leftPattern
  if(leftPattern){
    const identity=$('spec').parentNode.querySelector('[data-source-identity]')
    if(identity)identity.hidden=true
  }
  $('source-format').hidden=leftPattern||leftRtlFollow||!raw||!!specTabs.current&&specTabs.current.kind!=='spec'
  specFilesButton.hidden=leftPattern||leftRtlFollow||!raw||!!specTabs.current
  if($('spec-selection')){
    const leftCode=!leftPattern&&(leftRtlFollow||!!specTabs.current&&specTabs.current.kind!=='spec')
    $('spec-selection').hidden=$('source-format').hidden&&!leftCode
    $('spec-selection').textContent=leftCode?'比較元の範囲の関連':'仕様範囲の関連'
  }
  $('manual-requirement').hidden=leftPattern||leftRtlFollow||!raw||!!specTabs.current&&specTabs.current.kind!=='spec'
  // A normal raw specification render may still be reading its source.
  // load() cancels it when a different source actually replaces it.
  if((!raw&&!specTabs.current&&!leftRtlFollow)||leftPattern)cancelSourceLoad('spec')
  if(leftPattern){
    specTabs.invalidate()
    $('left-label').textContent='01　検証パタン'
    $('spec').parentNode.querySelector('h2 small').textContent=r.id
    $('spec').classList.remove('code')
    $('spec').innerHTML=patternPage(ps,patternOffset)||'<article>対応する検証パタンはありません。</article>'
  }else if(leftRtlFollow){
    specTabs.invalidate()
    const preview=leftRtlPreviewOwner===r.id&&!shownImpact.followAnchor
    $('left-label').textContent=preview?'01　未承認候補 RTL':'01　関連 RTL'
    $('spec').classList.add('code')
    const anchor=leftRtlAnchor
    $('spec').parentNode.querySelector('h2 small').textContent=anchor?db.get(anchor.artifact)?.path||anchor.artifact:'承認済みリンクなし'
    if(anchor){
      const changed=leftRtlJumpId!==anchor.id
      leftRtlJumpId=anchor.id
      load('spec',anchor.artifact,leftRtlRanges,changed?line(anchor):undefined)
    }
    else{
      leftRtlRanges=[];leftRtlJumpId=null
      cancelSourceLoad('spec');mounted.delete('spec')
      const pane=$('spec'), message=document.createElement('p')
      message.textContent=rtlAvailability(shownImpact,r).label
      pane.replaceChildren(message)
      if(shownImpact.previewAnchor){
        const candidate=document.createElement('button')
        candidate.textContent='候補 RTL を表示（未承認）'
        candidate.onclick=()=>{leftRtlPreviewOwner=r.id;leftRtlJumpId=null;render()}
        pane.append(candidate,' ')
      }
      const open=document.createElement('button')
      open.textContent='RTL ファイルを選択'
      open.onclick=async()=>{
        const owner=current.id, file=await specTabs.pickFile()
        if(!file||current.id!==owner)return
        if(file.artifactKind!=='rtl'){$('notice').textContent='左ペインに RTL ファイルを選択してください。';return}
        leftRtlFollow=false;leftRtlAnchor=null;leftRtlPreviewOwner=null;leftRtlRanges=[]
        specTabs.openFile(file.id);render()
      }
      pane.append(open)
    }
  }else if(specTabs.current){
    start=-1
    $('left-label').textContent=specTabs.current.kind==='spec'?'01　機能仕様':'01　比較元'
    $('spec').parentNode.querySelector('h2 small').textContent=specTabs.current.file.path
    $('spec').classList.toggle('code',specTabs.current.kind!=='spec')
    $('source-format').hidden=specTabs.current.kind!=='spec'
    specTabs.mount(load)
  }else if(raw){
    specTabs.invalidate()
    $('left-label').textContent='01　機能仕様'
    $('spec').classList.remove('code')
    start=-1
    const chosenFile=selectedSpecFile?.owner===r.id?selectedSpecFile:null
    // A chosen range may be outside the deferred preview window. Keep it
    // highlighted through subsequent pane changes as well as the initial jump.
    const specRanges=withPrimaryRange(spec(r),chosenFile?.anchor,remoteRangeOwners)
    const specArtifact=jumpSpec?jump.artifact:chosenFile?.id||specRanges[0]?.artifact||defaultFile('spec')
    const specView=mounted.get('spec')
    if(!preserveSpecScroll||specView?.art!==specArtifact||specView?.inputActive!==specRanges)
      load('spec',specArtifact,specRanges,jumpSpec?line(jump):
        chosenFile&&specView?.art!==specArtifact?chosenFile.firstLine:undefined,!!specScroll)
  }
  else{specTabs.invalidate();$('left-label').textContent='01　機能仕様';$('spec').classList.remove('code');displayList(r)}
  $('spec-tabs').style.display=leftPattern?'none':''
  if($('links').dataset.owner!==code.id){
    linkRequest?.abort()
    linkRequest=null
    linkOffset=0
  }
  if($('links').dataset.owner!==code.id||linksImpact!==impact){
    if($('links').dataset.owner!==code.id)linkOffset=impact.offset||0
    $('links').dataset.owner=code.id
    linkOffset=Math.min(linkOffset,Math.max(0,Math.ceil((impact.targetCount??impact.targets.length)/100)-1)*100)
    linksImpact=impact
    if(rightKind==='rtl'&&(!follow||!impact.followAnchor)){
      const warmed=new Set()
      for(const target of impact.targets){
        const anchor=target.anchor, file=anchor?.valid&&db.get(anchor.artifact)
        if(!file||file.artifactKind!=='rtl')continue
        const first=sourceWindowFirst(line(anchor),file.lines,page)
        const url='/api/lines/'+file.id+'/'+file.hash+'/'+first
        if(warmed.has(url))continue
        warmed.add(url)
        sourceRows.warm(url).catch(()=>{})
        svContextCache.warm(file,first)
        warmSourceMap(file.id,first,Math.min(page,file.lines-first+1))
        if(warmed.size===2)break
      }
    }
  }
  if(interfaceComponents!==shownImpact.components){
    interfaceComponents=shownImpact.components
    $('interface').innerHTML=interfaceBar(shownImpact)
  }
  deferredTopology.update(shownImpact.components)
  const previewMode=rtlPreviewMode(impact,{follow,enabled:candidatePreview,explicit:explicitRTL,kind:rightKind})
  const hasPreview=previewMode.hasCandidate
  $('candidate-preview').hidden=rightKind!=='rtl'||!hasPreview
  $('candidate-preview').setAttribute('aria-pressed',String(candidatePreview))
  $('candidate-preview').textContent=candidatePreview?'候補表示中':'候補を表示'
  const autoAnchor=previewMode.candidateShown&&candidateFocus?.owner===code.id?
    candidateFocus.anchor:previewMode.anchor
  if(rightKind==='rtl'&&follow&&autoAnchor&&!previewMode.candidateShown)lastFollowedRtlOwner=code
  rtlPrimaryAnchor=explicitRTL?.anchor||autoAnchor||null
  updateRelatedLinks(code,impact,linkOffset,rightKind==='rtl'&&!artifactTabs.current?rtlPrimaryAnchor:null)
  let specLocation=null
  if(raw&&!leftPattern&&!leftRtlFollow&&!specTabs.current){
    const ranges=withPrimaryRange(spec(r),selectedSpecFile?.owner===r.id?selectedSpecFile.anchor:null,remoteRangeOwners)
    const artifact=jumpSpec?jump.artifact:selectedSpecFile?.owner===r.id?selectedSpecFile.id:null
    specLocation=resolveScrollAnchor(ranges,artifact,jumpSpec?jump:null)
  }
  anchorScrollSync.setPair(rightKind==='rtl'&&!artifactTabs.current?specLocation:null,rtlPrimaryAnchor)
  sourceLocations.set('spec',specLocation)
  sourceLocations.set('rtl',rightKind==='rtl'&&!artifactTabs.current?(explicitRTL?.anchor||autoAnchor):null)
  // An explicit jump ends multi-candidate preview, but doesn't approve the link.
  // Keep its one proposed endpoint eligible without exposing other candidates.
  const explicitTarget=rightKind==='rtl'&&explicitRTL&&relatedTarget(impact,explicitRTL.anchor.id)
  const explicitCandidate=explicitTarget?.anchor?.valid&&!explicitTarget.anyApproved&&
    explicitTarget.anyProposed
  showCandidateBadge(explicitCandidate?explicitRTL.anchor:previewMode.candidateShown?autoAnchor:null)
  let rtlSummary=$('rtl-link-summary')
  if(!rtlSummary){
    rtlSummary=document.createElement('p');rtlSummary.id='rtl-link-summary'
    rtlSummary.className='independent-source-notice';$('rtl').before(rtlSummary)
  }
  rtlSummary.hidden=rightKind!=='rtl'
  if(!rtlSummary.hidden)rtlSummary.textContent=rtlLinkSummary(impact,code)
  const autoKey=autoAnchor?code.id+'|'+autoAnchor.id:null
  const autoLine=selectionContext.canReveal('rtl')&&autoKey&&autoKey!==lastAutoRTL?line(autoAnchor):undefined
  lastAutoRTL=autoKey
  const codeFile=comparisonSourceFile({jump:jumpRTL?jump.artifact:null,explicit:explicitRTL?.anchor,
    anchor:autoAnchor,follow,mounted:mounted.get('rtl')?.art,fallback:follow?null:defaultFile('rtl')})
  let independentNotice=$('independent-rtl-notice')
  if(!independentNotice){
    independentNotice=document.createElement('div')
    independentNotice.id='independent-rtl-notice'
    independentNotice.className='independent-source-notice'
    $('rtl').before(independentNotice)
  }
  independentNotice.hidden=!(rightKind==='rtl'&&follow&&!codeFile&&defaultFile('rtl'))
  if(!independentNotice.hidden){
    const label=document.createElement('span')
    label.textContent=rtlAvailability(impact,code).label+' · RTL原文を独立表示'
    independentNotice.replaceChildren(label)
    if(hasPreview){
      const candidate=document.createElement('button')
      candidate.textContent='未承認候補を表示'
      candidate.onclick=()=>$('candidate-preview').click()
      independentNotice.append(candidate)
    }
  }
  $('right-kind').value=rightKind
  $('rtl').hidden=!['rtl','spec','test'].includes(rightKind)
  window.dispatchEvent(new Event('sael:rtl-view'))
  if(rightKind!=='rtl')linkedColumnPanels.get('rtl').hidden=true
  $('rtl').classList.toggle('code',rightKind!=='spec')
  $('right-kind').classList.toggle('on',rightKind!=='rtl')
  $('verification').classList.toggle('code',rightKind==='sva')
  const rightLabel=$('right-file')
  rightLabel.textContent=rightKind==='rtl'?'RTL':rightKind==='spec'?'仕様':rightKind==='test'?'テストコード':rightKind==='pattern'?'検証パタン':rightKind==='evidence'?'実行証跡':rightKind==='log'?'ログ原文':'SVA'
  rightLabel.removeAttribute('title')
  const rightIdentity=rightLabel.parentNode.querySelector('[data-source-identity]')
  if(rightIdentity&&['pattern','evidence'].includes(rightKind)&&!artifactTabs.current)rightIdentity.hidden=true
  $('pattern-back').hidden=rightKind!=='sva'||!selectedPattern
  $('open-related-patterns').hidden=rightKind!=='rtl'||!!artifactTabs.current||!(remotePatterns.get(current.id)?.total??patterns(current).length)
  const manual=artifactTabs.current
  $('sva-structure').hidden=(manual?.kind||rightKind)!=='sva'
  $('sv-outline-open').hidden=(manual?.kind||rightKind)!=='rtl'
  $('sv-fold-enable').hidden=(manual?.kind||rightKind)!=='rtl'
  $('code-minimap-toggle').hidden=(manual?.kind||rightKind)!=='rtl'
  definitionButton.hidden=(manual?.kind||rightKind)!=='rtl'
  if(manual){
    rightKind=manual.kind
    $('right-kind').value=rightKind
    $('rtl').hidden=!['rtl','spec','test'].includes(rightKind)
    $('rtl').classList.toggle('code',rightKind!=='spec')
    $('verification').hidden=['rtl','spec','test'].includes(rightKind)
    $('verification').classList.toggle('code',['sva','log'].includes(rightKind))
    rightLabel.textContent=manual.file.path
    rightLabel.title=manual.file.path
    requests.get(['rtl','spec','test'].includes(rightKind)?'verification':'rtl')?.abort()
    const selected=leftPattern&&chosenPattern?sva(chosenPattern,selectedCheckpoint):null
    artifactTabs.mount(load,selected)
  }else if(rightKind==='spec'){
    artifactTabs.invalidate()
    $('verification').hidden=true
    const ranges=follow?spec(r):[]
    load('rtl',ranges[0]?.artifact||defaultFile('spec'),ranges)
  }else if(rightKind==='test'){
    artifactTabs.invalidate()
    $('verification').hidden=true
    const linked=follow?(chosenPattern?
      approvedChecks(chosenPattern,selectedCheckpoint,['test','uvm']):
      remotePattern?(remoteTests?.followActive||[]):
      visiblePatterns.flatMap(p=>approvedChecks(p,null,['test','uvm'])).sort(compareSourceAnchors)):[]
    const candidate=!linked.length?(remotePattern&&!chosenPattern?remoteTests?.candidateFirst:
      (chosenPattern?[chosenPattern]:visiblePatterns).map(p=>firstCandidateCheck(p,
        p===chosenPattern?selectedCheckpoint:null,['test','uvm'])).filter(Boolean).sort(compareSourceAnchors)[0]):null
    const mode=verificationPreviewMode(linked[0],candidate,{follow,enabled:candidatePreview,explicit:explicitTest})
    $('candidate-preview').hidden=!mode.hasCandidate
    showCandidateBadge(mode.candidateShown?mode.anchor:null)
    const auto=mode.anchor, autoKey=auto?r.id+'|'+auto.id:null
    const autoLine=autoKey&&autoKey!==lastAutoTest?line(auto):undefined
    lastAutoTest=autoKey
    const file=jumpRTL?jump.artifact:explicitTest?.anchor.artifact||auto?.artifact||
      (follow?null:defaultFile('test')||defaultFile('uvm'))
    const ranges=jumpRTL?[jump]:explicitTest?[explicitTest.anchor]:mode.candidateShown?[auto]:linked
    load('rtl',file,ranges,jumpRTL?line(jump):autoLine)
    if(!file&&follow&&remotePattern&&!chosenPattern&&!remoteTests)showVerificationRequest($('rtl'),r.id,'tests')
    else if(!file&&follow)showMissingComparison($('rtl'),{
      message:candidate?'承認済みのテストコードはありません。候補を明示して確認できます。':
        '選択中の要求または観測点に承認済みのテストコードがありません。',
      kinds:['test','uvm'],label:'テスト',hasCandidate:!!candidate})
  }else if(rightKind==='evidence'){
    artifactTabs.invalidate()
    $('rtl').hidden=true
    if(patternKey!=null){
      patternScroll=$('verification').scrollTop
      lastPattern=patternKey
      patternKey=null
    }
    renderEvidencePane(ps,r)
  }else if(rightKind==='log'){
    $('rtl').hidden=true;$('verification').hidden=false
    const pane=$('verification')
    cancelSourceLoad('verification');mounted.delete('verification')
    showMissingComparison(pane,{message:'ログ原文を選択してください。要求に対応する実行ログは「実行証跡」から開けます。',
      kinds:['log'],label:'ログ'})
  }else if(rightKind==='rtl'){
    artifactTabs.invalidate()
    $('verification').hidden=true
    if(!codeFile&&follow){
      if(defaultFile('rtl')){
        load('rtl',defaultFile('rtl'),emptyRanges,undefined,true)
      }else{
      void load('rtl',null,emptyRanges)
      const message=impact.previewAnchor?'承認済み RTL はありません。候補を明示して確認できます。':
        (impact.targetCount??impact.targets.length)?'解決済みの承認 RTL がありません。関連範囲と版を確認してください。':
        'この要求に RTL リンクは登録されていません。'
      showMissingComparison($('rtl'),{message,kinds:['rtl'],label:'RTL',hasCandidate:!!impact.previewAnchor})
      }
    }else if(restoring||!pinned||jumpRTL||previewMode.candidateShown||!$('rtl').childElementCount)
      load('rtl',codeFile,explicitRTL?withPrimaryRange(impact.followRanges,explicitRTL.anchor,remoteRangeOwners):previewMode.candidateShown?
        impact.previewRanges||candidateRanges(impact,codeFile):autoAnchor||selectionSync&&!follow&&!pinned?impact.followRanges:emptyRanges,jumpRTL?line(jump):autoLine,
        !!rtlScroll||(!autoAnchor&&!explicitRTL&&!jumpRTL))
  }else{
    artifactTabs.invalidate()
    cancelSourceLoad('rtl')
    $('verification').hidden=false
    if(rightKind!=='sva')cancelSourceLoad('verification')
    const key=rightKind+'|'+follow+'|'+r.id+'|'+ps.length+'|'+graphRevision+'|'+selectedPattern+'|'+selectedCheckpoint+'|'+(matrixGap||'')
    if(rightKind==='sva'){
      if(patternKey!==null){patternScroll=$('verification').scrollTop;lastPattern=patternKey}
      const selectionKey=r.id+'|'+(selectedPattern||'')+'|'+(selectedCheckpoint||'')
      if(explicitSVA?.key!==selectionKey)explicitSVA=null
      if(jumpSVA)explicitSVA={key:selectionKey,anchor:jump}
      const firstApproved=chosenPattern?approvedChecks(chosenPattern,selectedCheckpoint)[0]:remotePattern?
        remoteVerification?.followActive?.[0]:
        visiblePatterns.map(p=>approvedChecks(p)[0]).filter(Boolean).sort(compareSourceAnchors)[0]
      const candidate=!firstApproved?remotePattern&&!chosenPattern?remoteVerification?.candidateFirst:
        (chosenPattern?[chosenPattern]:visiblePatterns).map(p=>
          firstCandidateCheck(p,p===chosenPattern?selectedCheckpoint:null)
        ).filter(Boolean).sort(compareSourceAnchors)[0]:null
      const verificationMode=verificationPreviewMode(firstApproved,candidate,{follow,enabled:candidatePreview,explicit:explicitSVA})
      $('candidate-preview').hidden=!verificationMode.hasCandidate
      showCandidateBadge(verificationMode.candidateShown?verificationMode.anchor:null)
      const auto=verificationMode.anchor
      const autoKey=auto?selectionKey+'|'+auto.id:null
      const autoLine=autoKey&&autoKey!==lastAutoSVA?line(auto):undefined
      lastAutoSVA=autoKey
      const file=comparisonSourceFile({jump:jumpSVA?jump.artifact:null,explicit:explicitSVA?.anchor,
        anchor:auto,follow,mounted:mounted.get('verification')?.art,fallback:follow?null:defaultFile('sva')})
      patternKey=null
      load('verification',file,jumpSVA?[jump]:explicitSVA?[explicitSVA.anchor]:verificationMode.candidateShown?[candidate]:cs,
        jumpSVA?line(jump):autoLine,!auto&&!explicitSVA&&!jumpSVA)
      if(!file&&follow&&remotePattern&&!chosenPattern&&!remoteVerification)showVerificationRequest($('verification'),r.id,'assertions')
      else if(!file&&follow)showMissingComparison($('verification'),{
        message:candidate?'承認済みの観測コードはありません。候補を明示して確認できます。':
          '選択中の要求または観測点に承認済みの観測コードがありません。',
        kinds:['sva','checker','coverage'],label:'SVA / Checker',hasCandidate:!!candidate})
    }else if(patternKey!==key){
      patternKey=key
      const oldIndex=$('verification').querySelector('.pattern-index')
      const indexScroll=oldIndex?.scrollTop||0
      const focusedId=oldIndex?.contains(document.activeElement)?document.activeElement.dataset.id:null
      const oldDetail=$('verification').querySelector('.pattern-detail')
      const detailId=oldDetail?.dataset.patternId, detailScroll=oldDetail?.scrollTop||0
      $('verification').innerHTML=matrixGap?'<article class="matrix-gap"><strong>対応パタンなし</strong><p>'+esc(matrixGap)+'</p></article>':patternWorkspace(ps,patternOffset)
      const split=$('verification').querySelector('.pattern-workspace')
      if(split)setPatternRatio(split,patternListRatio)
      for(const grid of $('verification').querySelectorAll('table[data-grid-label]'))applyGrid(grid,{label:grid.dataset.gridLabel,rowCount:Number(grid.dataset.gridRows)})
      const newIndex=$('verification').querySelector('.pattern-index')
      if(newIndex)newIndex.scrollTop=indexScroll
      if(focusedId)newIndex?.querySelector('button[data-id="'+CSS.escape(focusedId)+'"]')?.focus({preventScroll:true})
      const newDetail=$('verification').querySelector('.pattern-detail')
      if(newDetail&&newDetail.dataset.patternId===detailId)newDetail.scrollTop=detailScroll
      $('verification').scrollTop=lastPattern===key?patternScroll:0
    }
  }
  $('topology').hidden=rightKind!=='rtl'||!$('topology').childElementCount
  const leftSearch=document.querySelector('[data-search-pane="spec"]')
  const rightSearch=document.querySelector('[data-search-pane="right"]')
  leftSearch.disabled=!specTabs.current&&!raw
  leftSearch.title=leftSearch.disabled?'原文を表示して検索してください':'表示中の原文を検索'
  rightSearch.disabled=!rightSearchPane(rightKind)
  rightSearch.title=rightSearch.disabled?'原文の比較対象を選択してください':'表示中の原文を検索'
  $('interface').hidden=rightKind!=='rtl'
  $('links').hidden=rightKind!=='rtl'
  $('pin').hidden=rightKind!=='rtl'
  updateSelectionDock(r,ps)
  renderComparePatterns(r,ps)
  const audit=r.executionAudit?.counts
  document.querySelector('footer small').textContent='検証記録　'+({not_run:'未実施',pass:'PASS記録',fail:'FAIL記録',stale:'版不一致',
    incomplete:'未完了',blocked:'保留',inconclusive:'判定不能'}[r.execution]||r.execution||'未実施')+
    (audit?' · 証跡監査 '+Object.entries(audit).map(([state,count])=>state+' '+count).join(' / '):'')
  $('status').textContent=r.id+'　'+r.title
  if(rightKind==='pattern'){
    const scroll=workGuide.take('verification')
    if(scroll)$('verification').scrollTo(scroll.x,scroll.y)
  }
  guideReady=!!(explicitRTL||previewMode.anchor)
  workGuide.update(r.id,rightKind,selectedPattern,selectedCheckpoint,guideReady,
    !$('candidate-preview').hidden&&!candidatePreview)
  rendering=false
  if(!raw&&!preserveSpecScroll)pendingFocus.add('spec')
  for(const id of pendingFocus)focusLine(id)
  pendingFocus.clear()
  if(specScroll){$('spec').scrollLeft=specScroll[0];$('spec').scrollTop=specScroll[1]}
  preserveSpecScroll=false
  if(rtlScroll)preserveRTLScroll=false
  if(rightScroll){$('verification').scrollLeft=rightScroll[0];$('verification').scrollTop=rightScroll[1]}
  if(restoreView){
    const view=restoreView
    restoreView=null
    if(view.current===current)view.scroll?.forEach(([x,y],i)=>{
      if(!view.sourcePositions?.[panes[i]])$(panes[i]).scrollTo(x,y)
    })
    if(view.current===current&&view.paneFocus){
      const pane=$(view.paneFocus.pane), target=$(view.paneFocus.id)
      if(pane&&target&&pane.contains(target))target.focus({preventScroll:true})
    }
    restoring=false
  }
  preserveRightScroll=false
  workModes.update(rightKind)
  const selectedTraces=new Set(selectionContext.value().related.filter(item=>item.kind==='Trace'&&
    item.scope?.ownerId===r.id&&item.scope?.snapshotId===snapshot.snapshotId).map(item=>item.id))
  const edgeFile=manual?.kind==='rtl'&&selectedTraces.size?manual.file.id:codeFile
  const hasEdges=rightKind==='rtl'&&(!manual||manual.kind==='rtl'&&selectedTraces.size)&&code===r&&(explicitRTL||autoAnchor||selectedTraces.size)
  if(hasEdges&&snapshot.windowed){
    setRemoteEdges({id:r.id,artifact:edgeFile,state:previewMode.candidateShown||explicitCandidate?'proposed':'approved',
      onlyAnchor:selectedTraces.size?null:explicitRTL?.anchor.id,traces:selectedTraces.size?[...selectedTraces].sort().join(','):''})
  }else{
    setRemoteEdges(null)
    // Child links remain navigable through the related-range bar. Connectors
    // belong only to the displayed requirement, including during navigation.
    const options={artifact:edgeFile,onlyAnchor:selectedTraces.size?null:explicitRTL?.anchor.id||null,directOnly:true,selectedTraces,
      includeProposed:previewMode.candidateShown||explicitCandidate}
    const pattern=rightKind==='pattern'&&!leftPattern&&!specTabs.current&&raw&&
      ps.find(p=>p.id===selectedPattern&&p.requirements?.includes(r.id))
    const patternEdge=pattern?{id:pattern.id,requirement:r.id,
      sources:r.sourceAnchors?.length?[]:spec(r),state:pattern.lifecycle}:null
    const indexState=(pending,error=false)=>window.dispatchEvent(new CustomEvent('sael:trace-index-state',{detail:{pending,error}}))
    const lookup=id=>db.get(id)
    const sourceIndex=activeTraceIndex?.owner===r&&activeTraceIndex.store===db?activeTraceIndex:
      createTraceSourceIndex(lookup,{onStart:count=>indexState(count),onReady:count=>indexState(count),
        onError:(_,count)=>indexState(count,true)})
    sourceIndex.owner=r;sourceIndex.store=db
    if(patternEdge)patternEdge.resolveSources=(artifact,window)=>{
      if(r.deferredSourceCount){
        const view=mounted.get('spec')
        if(view?.art!==artifact)return []
        return view.highlightIndex?.packed?paintAnchorsInWindow(view.highlightIndex,artifact,window):view.active
      }
      return r.sourceAnchors?.length?sourceIndex(r,artifact,window):patternEdge.sources
    }
    const directions=hasEdges?visible=>localTraceDirectionStates(impact,r,lookup,{...options,...visible,
      state:previewMode.candidateShown||explicitCandidate?'proposed':'approved'}):null
    emitEdges(rightKind==='rtl',[],hasEdges?visible=>traceEndpointGroups(impact,r,lookup,{...options,...visible,sourceIndex}):null,patternEdge,sourceIndex,directions)
  }
  persistWorkspace()
}
const reasonsDialog=document.createElement('dialog')
reasonsDialog.className='reasons-dialog'
reasonsDialog.setAttribute('aria-label','関連リンクの根拠')
reasonsDialog.innerHTML='<header><strong>関連リンクの根拠</strong><button>閉じる</button></header><div data-reasons></div>'+
  '<nav><button data-prev>前へ</button><small data-page></small><button data-next>次へ</button></nav>'
document.body.append(reasonsDialog)
let reasonsRequest=null
reasonsDialog.querySelector('button').onclick=()=>reasonsDialog.close()
reasonsDialog.addEventListener('close',()=>reasonsRequest?.abort())
async function openLinkReasonOwner(id){
  if(!id)return false
  reasonsDialog.close()
  reasonsRequest?.abort()
  raw=true;preserveRTLScroll=true
  return openCatalogItem(id,null,'Requirement')
}
async function showLinkReasons(index){
  const target=linksImpact?.targets[Number(index)]
  if(!target)return
  const anchorId=target.anchor.id
  reasonsRequest?.abort()
  const controller=reasonsRequest=new AbortController(), panel=reasonsDialog.querySelector('[data-reasons]')
  const owner=$('links').dataset.owner, prev=reasonsDialog.querySelector('[data-prev]'), next=reasonsDialog.querySelector('[data-next]')
  function localPage(start){
    const items=[], queue=[owner], seen=new Set(queue)
    let skipped=0
    for(const id of queue){
      for(const child of children.get(id)||[])if(!seen.has(child)){seen.add(child);queue.push(child)}
      for(const t of links(id,'implemented_by'))for(const ref of t.anchors){
        if(ref.anchorId!==anchorId)continue
        if(skipped++<start)continue
        items.push({ref,t,node:{id}})
        if(items.length===20)return items
      }
    }
    return items
  }
  async function loadPage(start){
    panel.textContent='根拠を取得中…';prev.disabled=next.disabled=true
    try{
      let rows,total=target.count
      if(snapshot.windowed){
        const query=new URLSearchParams({anchor:anchorId,start:String(start)})
        const response=await fetch(browse+'impact-reasons/'+owner+'?'+query,{signal:controller.signal})
        if(!response.ok)throw Error('根拠を取得できません。')
        const page=await response.json()
        rows=page.items;total=page.total
      }else rows=localPage(start)
      if(controller.signal.aborted)return
      panel.replaceChildren()
      for(const {ref,t,node} of rows){
        const article=document.createElement('article'), heading=document.createElement('strong'), reason=document.createElement('p')
        heading.textContent=t.id+' · '+node.id+' · '+(ref.role||'役割未登録')+' · '+(t.reviewState||'')
        reason.textContent=t.rationale?.trim()||'理由は未登録です。'
        const review=document.createElement('button')
        review.textContent='Traceをレビュー'
        review.onclick=()=>{
          reasonsDialog.close()
          controller.abort()
          document.dispatchEvent(new CustomEvent('sael:review-trace',{detail:t.id}))
        }
        const ownerLink=document.createElement('button')
        ownerLink.textContent='要求の仕様を開く · '+node.id
        ownerLink.onclick=()=>openLinkReasonOwner(node.id)
        article.append(heading,reason,ownerLink)
        if(snapshot.session)article.append(review)
        panel.append(article)
      }
      reasonsDialog.querySelector('[data-page]').textContent=(rows.length?start+1:0)+'–'+(start+rows.length)+' / '+total
      prev.disabled=start===0;next.disabled=start+20>=total
      prev.onclick=()=>loadPage(Math.max(0,start-20));next.onclick=()=>loadPage(start+20)
    }catch(error){if(!controller.signal.aborted){panel.textContent=error.message;prev.disabled=start===0;next.disabled=false;next.onclick=()=>loadPage(start);prev.onclick=()=>loadPage(Math.max(0,start-20))}}
  }
  reasonsDialog.showModal()
  await loadPage(0)
}
let definitionRequest=null
async function openDefinition(event,row){
  const pane=row.closest('#rtl'), view=pane&&mounted.get('rtl')
  if(!view||view.archiveFile||view.file.artifactKind!=='rtl')return false
  const caret=document.caretRangeFromPoint?.(event.clientX,event.clientY)
  const number=row.querySelector('.num')
  if(!caret||!number||!row.contains(caret.startContainer)||number.contains(caret.startContainer))return false
  const prefix=document.createRange()
  prefix.setStartAfter(number)
  prefix.setEnd(caret.startContainer,caret.startOffset)
  const text=prefix.toString()
  let column=sourceColumnLength(text)+1
  // A caret can land immediately after the last character of a word.
  if(/[A-Za-z0-9_$]$/.test(text)&&!/[A-Za-z0-9_$]/.test(caret.startContainer.textContent?.[caret.startOffset]||''))column--
  return requestDefinition(view,Number(row.querySelector('.num').textContent),column)
}
async function requestDefinition(view,line,column){
  definitionRequest?.abort()
  const controller=new AbortController()
  definitionRequest=controller
  const query=new URLSearchParams({artifact:view.art,hash:view.hash,
    line:String(line),column:String(column),deferred:'1'})
  try{
    let result
    while(true){
      const response=await fetch('/api/v1/sv-definition?'+query,{signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session||''}})
      if(response.status!==202&&response.status!==429){
        if(!response.ok)throw Error('定義を取得できません。')
        result=await response.json();break
      }
      if(controller.signal.aborted||mounted.get('rtl')!==view)return true
      $('notice').textContent='RTL定義索引を準備中…'
      await new Promise((resolve,reject)=>{
        const abort=()=>{clearTimeout(timer);reject(new DOMException('Aborted','AbortError'))}
        const timer=setTimeout(()=>{controller.signal.removeEventListener('abort',abort);resolve()},750)
        controller.signal.addEventListener('abort',abort,{once:true})
      })
    }
    if(controller.signal.aborted||mounted.get('rtl')!==view)return true
    if(!result){$('notice').textContent='一意に解決できる定義がありません。';return true}
    if(result.kind==='macro-unresolved'){$('notice').textContent=result.name+' · マクロ定義を解決できません（'+result.reason+'）。展開元のみ特定';return true}
    const sites=result.expansionSpan&&result.span?' · 定義 L'+result.span.startLine+':'+result.span.startColumn+
      ' / 呼出 L'+result.expansionSpan.startLine+':'+result.expansionSpan.startColumn:''
    if(result.kind==='macro-expanded-source'&&result.origins?.length>1){
      const dialog=document.createElement('dialog')
      dialog.setAttribute('aria-label','マクロ定義の選択')
      const heading=document.createElement('h2');heading.textContent=result.name+' · 定義が複数あります'
      const call=document.createElement('p')
      call.textContent='呼出 L'+result.expansionSpan.startLine+':'+result.expansionSpan.startColumn
      dialog.append(heading,call)
      for(const origin of result.origins){
        const button=document.createElement('button')
        button.textContent=origin.artifactId+' · L'+origin.startLine+':'+origin.startColumn
        button.disabled=!filesById.has(origin.artifactId)
        button.onclick=async()=>{
          dialog.close()
          if(mounted.get('rtl')!==view||accessRevoked)return
          await navigateDefinition(view,{artifactId:origin.artifactId,span:origin},result.name+' · マクロ定義')
        }
        dialog.append(button)
      }
      const close=document.createElement('button');close.textContent='閉じる';close.onclick=()=>dialog.close()
      dialog.append(close);document.body.append(dialog)
      dialog.addEventListener('close',()=>dialog.remove(),{once:true})
      dialog.showModal();return true
    }
    const label=(result.kind==='macro-expanded-source'?result.name+' · 展開元'+
      (result.origins?.length>1?'（先頭 / '+result.origins.length+'範囲）':''):
      result.kind==='macro-source-candidate'?result.name+' · マクロ定義候補（展開未評価）':result.name+' の定義')+sites
    await navigateDefinition(view,result,label)
  }catch(error){if(!controller.signal.aborted)$('notice').textContent=error.message}
  return true
}

async function navigateDefinition(view,target,label){
  if(!target.span||accessRevoked||mounted.get('rtl')!==view)return
  if(target.artifactId&&target.artifactId!==view.art){
    artifactTabs.openFile(target.artifactId,target.span.startLine,target.span)
    if(narrowViewport.matches&&$('workspace').dataset.mobileSplit!=='true')setMobilePane('right')
    $('notice').textContent=label+' · '+target.artifactId
    return
  }
  clearSearchHighlight()
  searchHighlight={artifact:view.art,span:target.span}
  mounted.delete('rtl')
  await load('rtl',view.art,view.inputActive,target.span.startLine)
  $('notice').textContent=label
}

// Keyboard users can select an identifier from a displayed source line.
function openDefinitionPicker(target){
  const pane=$('rtl'), view=mounted.get('rtl')
  if(!view||view.archiveFile||view.file.artifactKind!=='rtl')return false
  const rows=[...pane.querySelectorAll('.row')]
  const top=pane.getBoundingClientRect().top+1
  const row=target.closest('.row')||rows[firstRowAfter(rows.length,i=>rows[i].getBoundingClientRect().bottom,top)]
  const rowsByLine=new Map(rows.map(item=>[item.dataset.sourceLine,item]))
  if(!row||!pane.contains(row))return false
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','RTL 定義へ移動')
  const form=document.createElement('form'), label=document.createElement('label')
  const lineLabel=document.createElement('label'), lines=document.createElement('select')
  lineLabel.textContent='表示行 '
  for(const item of rows){
    const option=document.createElement('option')
    option.value=item.dataset.sourceLine;option.textContent='L'+option.value
    lines.append(option)
  }
  lines.value=row.dataset.sourceLine
  lineLabel.append(lines)
  label.textContent='識別子 '
  const select=document.createElement('select')
  const go=document.createElement('button'), cancel=document.createElement('button')
  function fill(){
    select.replaceChildren()
    const item=rowsByLine.get(lines.value)
    if(!item)return
    const range=document.createRange()
    range.setStartAfter(item.querySelector('.num'))
    const more=item.querySelector('.column-more')
    if(more)range.setEndBefore(more)
    else range.setEndAfter(item.lastChild)
    const text=range.toString()
    let count=0,offset=0,column=1
    for(const match of text.matchAll(/[A-Za-z_][A-Za-z0-9_$]*/g)){
      column+=sourceColumnLength(text.slice(offset,match.index))
      offset=match.index
      const option=document.createElement('option')
      option.value=String(column)
      option.textContent=match[0]+' · 列 '+option.value
      select.append(option)
      if(++count===200)break
    }
    go.disabled=!count
  }
  lines.onchange=fill
  fill()
  label.append(select)
  go.textContent='定義へ移動';cancel.textContent='閉じる';cancel.type='button'
  cancel.onclick=()=>dialog.close()
  form.append(lineLabel,label,go,cancel);dialog.append(form);document.body.append(dialog)
  dialog.addEventListener('close',()=>{dialog.remove();if(target.isConnected)target.focus()},{once:true})
  form.onsubmit=event=>{
    event.preventDefault()
    const column=Number(select.value)
    dialog.close()
    if(mounted.get('rtl')===view&&column)requestDefinition(view,Number(lines.value),column)
  }
  dialog.showModal();select.focus()
  return true
}
const definitionButton=document.createElement('button')
definitionButton.id='definition-open'
definitionButton.textContent='定義へ'
definitionButton.title='RTL本文または関連行で Alt+Enter'
$('sv-outline-open').before(definitionButton)
$('rtl').tabIndex=0
$('rtl').setAttribute('aria-label','比較原文。Alt+Enter で RTL 定義を選択')
definitionButton.onclick=()=>openDefinitionPicker(definitionButton)
document.onclick=async e=>{
  if(e.target.closest('[data-impact-files]')){showImpactFiles();return}
  selectionLookup.cancel()
  const obligation=e.target.closest('[data-checkpoint-obligations]')
  if(obligation){
    const pattern=checkpointPatterns.get(obligation.dataset.patternId)
    const position=pattern?itemPosition(pattern.expected,obligation.dataset.checkpointObligations):-1
    if(position<0){$('notice').textContent='チェックポイントを再表示してください。';return}
    try{
      const {openCheckpointObligations}=await import('../features/verification-plan/checkpoint-obligations.mjs')
      openCheckpointObligations(pattern.expected[position],{request:fetch,snapshot,openRequirement:async id=>{
        await openCatalogItem(id)
      }})
    }catch(error){$('notice').textContent='検証義務を表示できません。'+error.message}
    return
  }
  const checkpointEvidence=e.target.closest('[data-checkpoint-evidence]')
  if(checkpointEvidence){
    const result=checkpointEvidence.nextElementSibling
    result.hidden=!result.hidden
    checkpointEvidence.setAttribute('aria-expanded',String(!result.hidden))
    if(result.hidden)inlineEvidenceRequests.get(result)?.abort()
    else loadCompareEvidence(result,checkpointEvidence.dataset.patternId,
      checkpointEvidence.dataset.checkpointEvidence,0,false,true).then(()=>{
        const summary=result.querySelector('strong')
        if(summary && result.dataset.evidenceKey===[checkpointEvidence.dataset.patternId,
            checkpointEvidence.dataset.checkpointEvidence].join('/')){
          checkpointEvidence.textContent=summary.textContent+
            (result.dataset.otherProfile==='true'?' · 別Profileあり':'')
        }
      })
    return
  }
  const sectionPage=e.target.closest('[data-section-page]')
  if(sectionPage){
    const card=sectionPage.closest('.pattern-card'), p=card&&db.get(card.dataset.id)
    const section=sectionPage.dataset.section, offset=Number(sectionPage.dataset.sectionPage)
    if(!p||!['preconditions','stimulus','expected'].includes(section)||!Number.isSafeInteger(offset))return
    const forward=offset>(patternSectionOffsets.get(p.id+'/'+section)||0)
    rememberPatternSection(p.id+'/'+section,offset)
    const template=document.createElement('template');template.innerHTML=pattern(p)
    const replacement=template.content.firstElementChild
    card.replaceWith(replacement)
    const controls=[...replacement.querySelectorAll('[data-section="'+section+'"]:not(:disabled)')]
    ;(controls[forward?controls.length-1:0]||controls[0])?.focus({preventScroll:true})
    return
  }
  const definitionRow=(e.ctrlKey||e.metaKey)&&e.target.closest('#rtl .row')
  if(definitionRow){await openDefinition(e,definitionRow);return}
  if(e.target.closest('dialog'))return
  const traceReview=e.target.closest('[data-review-trace]')
  if(traceReview){
    document.dispatchEvent(new CustomEvent('sael:review-trace',{detail:traceReview.dataset.reviewTrace}))
    return
  }
  const fieldLoad=e.target.closest('[data-field-load]')
  if(fieldLoad){
    const field=fieldLoad.closest('[data-field-pattern]')
    const {fieldPattern:pattern,fieldKind:kind,fieldId:id}=field.dataset
    const start=fieldOffsets.get(fieldKey(pattern,kind,id))||0
    fieldErrors.delete(remoteFieldKey(pattern,kind,id,start))
    ensureRemoteField(pattern,kind,id,start)
    fieldLoad.disabled=true
    fieldLoad.textContent='取得中…'
    return
  }
  const fieldStep=e.target.closest('[data-field-page]')
  if(fieldStep){
    const field=fieldStep.closest('[data-field-pattern]')
    const pattern=db.get(field?.dataset.fieldPattern)
    if(!pattern)return
    const {fieldKind:kind,fieldId:id}=field.dataset
    const key=fieldKey(pattern.id,kind,id)
    const forward=Number(fieldStep.dataset.fieldPage)>(fieldOffsets.get(key)||0)
    fieldOffsets.delete(key)
    fieldOffsets.set(key,Number(fieldStep.dataset.fieldPage))
    while(fieldOffsets.size>256)fieldOffsets.delete(fieldOffsets.keys().next().value)
    if(deferredPatterns.has(pattern.id)||snapshot.deferredPatternOwners?.[pattern.id])
      ensureRemoteField(pattern.id,kind,id,Number(fieldStep.dataset.fieldPage))
    field.innerHTML=fieldContents(pattern,kind,id)
    const controls=field.querySelectorAll('[data-field-page]:not(:disabled)')
    ;(forward?controls[controls.length-1]:controls[0])?.focus({preventScroll:true})
    return
  }
  const reasonId=e.target.closest('[data-link-reasons]')?.dataset.linkReasons
  if(reasonId!==undefined){await showLinkReasons(reasonId);return}
  const column=e.target.closest('[data-column-line]')
  if(column){
    const pane=column.closest('#rtl,#spec,#verification')
    const mountedFile=mounted.get(pane?.id)
    columnFile=mountedFile?.file||db.get(column.dataset.columnArt)
    if(!columnFile)return
    columnLine=Number(column.dataset.columnLine)
    const input=mountedFile?.archiveFile?null:mountedFile?.inputActive
    const remote=input&&remoteRangeOwners.get(input)
    const ranges=input&&rangeRenderCache.get(input)?.get(columnFile.id)
    columnSelection=remote?{remote}:ranges?{index:ranges.index,active:ranges.active}:null
    columnDialog.showModal()
    showColumns(Number(column.dataset.columnStart)||1)
    return
  }
  const componentId=e.target.closest('[data-topology-component]')?.dataset.topologyComponent
  if(componentId){
    const component=db.get(componentId), artifact=component?.typedComponent?.rtlCheck?.artifactId
    if(!artifact)return
    const anchor=implementation(pinned||current).active.find(a=>a.artifact===artifact)
    rightKind='rtl';follow=true;assertions=false
    if(anchor)render(anchor)
    else{artifactTabs.follow();artifactTabs.invalidate();render();load('rtl',artifact,[],1)}
    return
  }
  const anchorStep=e.target.closest('[data-hit-anchor-step]')?.dataset.hitAnchorStep
  if(anchorStep){
    hitAnchorOffset=Math.max(0,Math.min(Math.ceil(hitAnchorTotal/hitAnchorPageSize)-1,
      Math.floor(hitAnchorOffset/hitAnchorPageSize)+Number(anchorStep)))*hitAnchorPageSize
    hitOwnerOffset=0
    hitLocalOwners=null
    await showHitPage()
    return
  }
  const detailOwner=e.target.closest('[data-hit-owner-detail]')?.dataset.hitOwnerDetail
  if(detailOwner&&hitArtifact){
    openReverseDetails(detailOwner,{artifact:hitArtifact,first:String(hitLine),column:String(hitRange?.column||1),
      last:String(hitRange?(hitRange.lastLine||hitLine):hitLine+1),endColumn:String(hitRange?.endColumn||1)})
    return
  }
  const ownerStep=e.target.closest('[data-hit-owner-step]')?.dataset.hitOwnerStep
  if(ownerStep){hitOwnerOffset=Math.max(0,hitOwnerOffset+Number(ownerStep)*hitOwnerPageSize);await showHitPage();return}
  const patternPageStep=e.target.closest('[data-pattern-page]')?.dataset.patternPage
  if(patternPageStep){
    const list=patterns(current)
    const remote=remotePatterns.get(current.id)
    if(remote){
      const offset=Math.max(0,Math.min(Math.ceil(remote.total/patternPageSize)-1,
        Math.floor(remote.offset/patternPageSize)+Number(patternPageStep)))*patternPageSize
      linkRequest?.abort()
      const controller=new AbortController(), owner=current.id, intent=navigation
      linkRequest=controller
      const isCurrent=()=>!controller.signal.aborted&&linkRequest===controller&&
        navigation===intent&&current.id===owner
      try{
        if(!await fetchPatternPage(owner,{start:offset},controller.signal)||!isCurrent())return
        selectedPattern=null;selectedCheckpoint=null;patternKey=null
        preserveSpecScroll=true
        render()
        $(leftPattern?'spec':'verification').scrollTop=0
      }catch(error){if(isCurrent()&&error.name!=='AbortError')$('notice').textContent=error.message}
      return
    }
    const last=Math.max(0,Math.ceil(list.length/patternPageSize)-1)
    patternOffset=Math.max(0,Math.min(last,Math.floor(patternOffset/patternPageSize)+Number(patternPageStep)))*patternPageSize
    if(!leftPattern){selectedPattern=null;selectedCheckpoint=null;patternKey=null}
    render()
    $(leftPattern?'spec':'verification').scrollTop=0
    return
  }
  const checkpoint=e.target.closest('[data-checkpoint]')
  if(checkpoint){
    const card=checkpoint.closest('.pattern-card')
    selectedPattern=card?.dataset.id||selectedPattern
    selectedCheckpoint=checkpoint.dataset.checkpoint
    if(leftPattern&&checkpoint.closest('#spec')){
      if(follow&&!artifactTabs.current&&!['test','sva','evidence'].includes(rightKind)){rightKind='sva';assertions=true}
    }else{rightKind='pattern';assertions=false}
    patternKey=null;preserveSpecScroll=true;preserveRightScroll=true;render()
    return
  }
  if(e.target.closest('#pattern-back')){
    rightKind='pattern';assertions=false;preserveSpecScroll=true;preserveRightScroll=true;render()
    return
  }
  const linkPage=e.target.closest('[data-link-page]')?.dataset.linkPage
  if(linkPage){
    relatedSteps.reset()
    const pageButton=e.target.closest('[data-link-page]')
    const restorePageFocus=e.detail===0&&document.activeElement===pageButton
    const owner=db.get($('links').dataset.owner)
    const result=implementation(owner)
    const offset=Math.max(0,Math.min(Math.ceil((result.targetCount??result.targets.length)/100)-1,Math.floor(linkOffset/100)+Number(linkPage)))*100
    if(result.remoteId){
      linkRequest?.abort()
      const controller=new AbortController(), intent=navigation
      linkRequest=controller
      relatedPageRequest=controller
      const isCurrent=()=>!controller.signal.aborted&&linkRequest===controller&&
        navigation===intent&&$('links').dataset.owner===owner.id
      try{
        const response=await fetch(browse+'impact/'+result.remoteId+'?start='+offset,{signal:controller.signal})
        if(!isCurrent())return
        if(!response.ok)throw Error('リンクを取得できません。')
        const page=await response.json()
        if(!isCurrent())return
        result.targets=page.targets
        result.offset=offset
      }catch(error){
        if(isCurrent()&&error.name!=='AbortError')$('notice').textContent=error.message
        return
      }
    }
    linkOffset=offset
    const shouldRestoreFocus=restorePageFocus&&document.activeElement===pageButton
    updateRelatedLinks(owner,result,linkOffset,rightKind==='rtl'&&!artifactTabs.current?rtlPrimaryAnchor:null)
    if(shouldRestoreFocus){
      const links=$('links')
      const next=links.querySelector('[data-link-page="'+linkPage+'"]:not(:disabled)')||
        links.querySelector('[data-link-page]:not(:disabled)')||links.querySelector('button:not(:disabled)')
      next?.focus({preventScroll:true})
    }
    return
  }
  const hit=e.target.closest('[data-hit]')
  if(hit){
    // A previous text selection must not suppress keyboard activation.
    if(e.detail>0&&!window.getSelection().isCollapsed)return
    hitFromSearch=false
    hitRange=null
    hitLine=Number(hit.dataset.line)
    hitArtifact=hit.dataset.artifact
    // Resolve specification and RTL text to source columns. Line numbers and
    // keyboard activation keep line lookup.
    if(e.detail>0&&!e.target.closest('.num,button,a')&&
        (hit.closest('#rtl')||hit.closest('#spec')&&
          (hit.classList.contains('raw')||hit.classList.contains('md-rendered')))){
      hitRange=pointerSourceRange(hit,e.clientX,e.clientY)
    }
    if(hitRange){
      hitAnchorPage=null
      hitAnchors=snapshot.windowed?[]:columnHighlights(spans.get(hitArtifact),hitLine,hitRange.column,hitRange.endColumn).map(a=>a.id)
      hitAnchorTotal=hitAnchors.length
      hitAnchorOffset=0;hitOwnerOffset=0;hitLocalOwners=null
      await showHitPage()
      return
    }
    hitAnchorPage=snapshot.lazyAnchors?null:anchorsPageAt(spans.get(hitArtifact),hitLine,0,hitAnchorPageSize)
    if(hitAnchorPage){hitAnchorPage.start=0;hitAnchorTotal=hitAnchorPage.total}
    hitAnchors=snapshot.windowed?[]:anchorsAt(spans.get(hit.dataset.artifact),hitLine).map(anchor=>anchor.id)
    hitAnchorOffset=0
    hitOwnerOffset=0
    hitLocalOwners=null
    await showHitPage()
    return
  }
  const id=e.target.closest('[data-id]')?.dataset.id
  if(!id)return
  if(id==='prevReq')return choose(reqs[start-1])
  if(id==='nextReq')return choose(reqs[start+windowSize])
  let item=db.get(id)||known.get(id)
  if(!item&&e.target.closest('#links button[data-id]')){
    const anchor=relatedTarget(linksImpact,id)?.anchor
    if(anchor?.valid){item=anchor;db.set(id,anchor)}
  }
  const observedCheckpoint=e.target.closest('[data-observed-checkpoint]')
  if(observedCheckpoint){
    selectedPattern=observedCheckpoint.closest('.pattern-card')?.dataset.id||selectedPattern
    selectedCheckpoint=observedCheckpoint.dataset.observedCheckpoint
    preserveSpecScroll=true
  }
  const stimulusLink=e.target.closest('[data-stimulus]')
  if(stimulusLink){
    selectedPattern=stimulusLink.closest('.pattern-card')?.dataset.id||selectedPattern
    selectedCheckpoint=null
    preserveSpecScroll=true
  }
  if(!item&&snapshot.lazyAnchors&&/^[A-Z][A-Z0-9_-]*$/.test(id)){
    const signal=selectionLookup.begin()
    try{
      const response=await fetch(browse+'anchor/'+id,{signal})
      if(!response.ok)return
      item=await response.json()
      if(!selectionLookup.isCurrent(signal))return
      db.set(id,item)
    }catch(error){if(selectionLookup.isCurrent(signal)&&error.name!=='AbortError')failedWindow();return}
  }
  if(item?.kind==='Requirement'){
    if(e.target.closest('#status')){
      raw=true;preserveRTLScroll=rightKind==='rtl'
      $('status').tabIndex=-1
      chooseLinkedRequirement(item)
      $('status').focus({preventScroll:true})
      return
    }
    return choose(item)
  }
  if(item?.kind==='VerificationPattern'){
    if(leftPattern&&e.target.closest('#spec')){
      selectedPattern=item.id;selectedCheckpoint=item.expected[0]?.id||null
      if(follow&&!artifactTabs.current&&!['test','sva'].includes(rightKind)){rightKind='sva';assertions=true}
      preserveSpecScroll=true;render()
      return
    }
    artifactTabs.follow();artifactTabs.invalidate()
    if(selectedPattern!==item.id)selectedCheckpoint=null
    selectedPattern=item.id
    selectedCheckpoint??=item.expected[0]?.id||null
    rightKind='pattern';assertions=false;patternKey=null;preserveSpecScroll=true;preserveRightScroll=true;render()
    return
  }
  if(id==='requirement'){raw=true;render();return}
  if(id==='test'||id==='assert'||db.get(item?.artifact)?.artifactKind==='sva')preserveSpecScroll=true
  if(db.get(item?.artifact)?.artifactKind==='sva'){
    const owners=incoming.get(item.id)||[]
    const index=patterns(current).findIndex(p=>owners.has(p.id))
    if(index>=0)patternOffset=Math.floor(index/patternPageSize)*patternPageSize
  }
  if(id==='implementation'){
    rightKind='rtl';assertions=false;preserveSpecScroll=true
    relatedSteps.reset()
    relatedPageRequest?.abort()
    navigateRelated(1,true);return
  }
  if(id==='test')rightKind='pattern'
  if(id==='assert'||['sva','checker','coverage'].includes(db.get(item?.artifact)?.artifactKind))rightKind='sva'
  else if(['test','uvm'].includes(db.get(item?.artifact)?.artifactKind))rightKind='test'
  else if(db.get(item?.artifact)?.artifactKind==='rtl')rightKind='rtl'
  render(item)
}

window.addEventListener('sael:source-trace',async event=>{
  const {artifact,hash,line,column,endColumn}=event.detail||{}
  const file=db.get(artifact)
  if(file?.kind!=='Artifact'||file.artifactKind!=='rtl'||file.hash!==hash||!Number.isSafeInteger(line)||line<1||
    !Number.isSafeInteger(column)||!Number.isSafeInteger(endColumn)||column<1||endColumn<=column){
    $('notice').textContent='原文の版が一致しません。再読み込みしてください。'
    return
  }
  // This is an explicit navigation too. Fence pending requirement and source
  // navigation before loading, so an older response cannot replace this trace.
  cancelNavigation()
  clearSearchHighlight()
  searchHighlight={artifact,span:{startLine:line,endLine:line,startColumn:column,endColumn}}
  rightKind='rtl';assertions=false;setMobilePane('right')
  const token=navigation
  await load('rtl',artifact,[],line)
  if(token!==navigation)return
  hitFromSearch=true
  hitLine=line;hitArtifact=artifact
  hitRange={column,endColumn}
  if(!snapshot.windowed){
    hitAnchors=columnHighlights(spans.get(artifact),line,column,endColumn).map(a=>a.id)
    hitAnchorTotal=hitAnchors.length
    hitAnchorPage=null
  }else hitAnchorPage=null
  hitAnchorOffset=0;hitOwnerOffset=0;hitLocalOwners=null
  await showHitPage()
})

window.addEventListener('sael:source-jump',async event=>{
  const sourceContext=event.detail?.sourceContext
  if(sourceContext&&(sourceContext.snapshotId!==snapshot.snapshotId||sourceContext.profileId!==snapshot.profileId||
      (sourceContext.projectId&&sourceContext.projectId!==snapshot.projectId))){
    $('notice').textContent='参照元の版・profile・プロジェクトが変わりました。決定表を再読込してください。'
    return
  }
  const pane=event.detail?.pane, view=mounted.get(pane)
  if(event.detail?.search&&view?.archiveFile&&view.art===event.detail.artifact&&view.hash===event.detail.hash){
    if(!validSourceJumpSpan(event.detail.span,view.file.lines))return
    cancelNavigation()
    clearSearchHighlight()
    searchHighlight={artifact:view.art,span:event.detail.span}
    mounted.delete(pane)
    await load(pane,view.art,view.inputActive,event.detail.span.startLine,false,null,view.archiveFile)
    return
  }
  const detail=event.detail||{}, artifact=db.get(detail.artifact)
  if(artifact&&!sourceJumpMatchesArtifact(detail,artifact)){
    $('notice').textContent='参照元のファイル版が変わりました。参照元を再読込してください。'
    return
  }
  if(!artifact||artifact.kind!=='Artifact'||!detail.span){
    $('status').textContent='移動先の原文が表示中の版に見つかりません。再読込してください。'
    return
  }
  const span=detail.span
  if(!validSourceJumpSpan(span,artifact.lines)){
    $('status').textContent='移動先の範囲が原文と一致しません。再読込してください。'
    return
  }
  const targetPane=artifact.artifactKind==='spec'?'spec':artifact.artifactKind==='rtl'?'rtl':'verification'
  // The right pane owns the RTL pin even when a jump would switch it to
  // verification. Explicit navigation may proceed only after the user unpins.
  const pinAtJump=pinned
  if(pinAtJump&&targetPane!=='spec'&&
    !confirm('RTLペインは '+pinAtJump.id+' に固定中です。固定を解除して移動しますか？'))return
  if((!pinAtJump||targetPane==='spec')&&!selectionContext.canReveal(targetPane,true)){
    const view=selectionContext.value().paneViews[targetPane]
    if(!view?.pinned||!confirm(targetPane+' ペインは固定中です。固定を解除して移動しますか？'))return
    selectionContext.paneView(targetPane,{pinned:false})
    if(!selectionContext.canReveal(targetPane,true))return
  }
  // An explicit source jump supersedes any pending requirement navigation,
  // even when its own requirement is already cached.
  cancelNavigation()
  clearSearchHighlight()
  if(detail.search){
    searchHighlight={artifact:artifact.id,span:detail.span}
    for(const [id,view] of mounted)if(view.art===artifact.id)mounted.delete(id)
  }
  const requirement=(detail.relatedIds||[]).map(id=>db.get(id)||known.get(id)).find(item=>item?.kind==='Requirement')
  if(requirement){
    current=requirement
    if(snapshot.windowed&&!loaded.has(requirement.id)){
      const token=navigation,controller=new AbortController()
      pendingWindow=controller
      $('review-open').disabled=true
      $('status').textContent=requirement.id+'　仕様とリンクを取得中…'
      try{
        await fetchWindow(requirement.id,controller.signal)
        if(token!==navigation)return
        pendingWindow=null
        $('review-open').disabled=false
        current=db.get(requirement.id)||requirement
      }catch(error){
        if(error.name!=='AbortError'&&token===navigation){cancelNavigation();failedWindow()}
        return
      }
    }
  }
  const kind=artifact.artifactKind
  if(pinAtJump&&targetPane!=='spec'){
    if(pinned!==pinAtJump){
      $('notice').textContent='固定状態が変わりました。移動先を選び直してください。'
      return
    }
    pinned=null
    selectionContext.paneView('rtl',{pinned:false})
  }
  const selectionPane=kind==='spec'?'spec':kind==='rtl'?'rtl':'verification'
  if(requirement&&selectionContext.value().primary?.id!==requirement.id)
    publishSelectionContext(selectWorkspaceTarget(requirement,selectionPane))
  if(detail.conditionSelection){
    const prior=selectionContext.value().revision
    const context=selectionContext.setCondition(detail.conditionSelection)
    if(context.revision!==prior)publishSelectionContext(context,{originPaneId:'condition',interactionKind:'user'})
  }
  publishSelectionContext(selectionContext.pane(selectionPane,'Artifact',artifact.id,span,{
    originPaneId:selectionPane,revisionId:snapshot.snapshotId,
    scope:{artifactId:artifact.id,instanceId:snapshot.instanceId??null}}))
  if(requirement)window.dispatchEvent(new CustomEvent('sael:requirement-change'))
  setMobilePane(kind==='spec'?'spec':'right')
  raw=true;preserveSpecScroll=false
  if(kind==='sva'||kind==='checker'||kind==='coverage'){rightKind='sva';assertions=true;preserveRightScroll=false}
  else if(kind==='test'||kind==='uvm'){rightKind='test';assertions=false;preserveRTLScroll=false}
  else if(kind==='rtl'){rightKind='rtl';preserveRTLScroll=false}
  else if(kind==='log'&&/\.(log|txt|json|jsonl|csv|out)$/i.test(artifact.path)){
    artifactTabs.openFile(artifact.id,span.startLine,span)
    return
  }
  const jump={id:'JUMP-'+artifact.id,artifact:artifact.id,kind:'Anchor',valid:true,snapshot:{span}}
  render(jump)
  if(detail.focusSource){
    const sourcePane=$(targetPane)
    if(sourcePane){
      if(!sourcePane.hasAttribute('tabindex'))sourcePane.tabIndex=-1
      sourcePane.focus({preventScroll:true})
    }
  }
})
let relatedNavigation=null,relatedPageRequest=null
const quickOpen=document.createElement('dialog')
quickOpen.id='quick-open'
quickOpen.setAttribute('aria-label','検索と操作')
quickOpen.innerHTML='<header><strong>検索と操作</strong><button data-close>閉じる</button></header>'+
  '<p data-context></p><label>検索範囲 <select data-scope></select></label>'+
  '<input type="search" aria-label="ID・名前・操作で検索" placeholder="ID・名前・操作で検索"><p role="status"></p><div data-results></div>'+
  '<footer><button data-prev>前の100件</button> <button data-next>次の100件</button></footer>'
document.body.append(quickOpen)
const quickInput=quickOpen.querySelector('input'), quickResults=quickOpen.querySelector('[data-results]')
const quickScope=quickOpen.querySelector('[data-scope]')
for(const [value,label] of PALETTE_SCOPES)quickScope.add(new Option(label,value))
let quickTicket=0, quickTimer,quickOffset=0,quickTotal=0,quickOpener=null,quickFindRequest=null
const quickHistory=createPaletteHistory()
let quickSelected=null,quickActiveScope='all',lastSearchScope='all',quickScrollRestore=null
function rememberQuick(selected=null){
  quickSelected=selected
  quickHistory.save(quickActiveScope,{term:quickInput.value,offset:quickOffset,selected,scrollTop:quickResults.scrollTop})
}
function closeQuick(){
  rememberQuick(quickSelected)
  quickOpen.close()
}
function restoreQuickScroll(){
  if(quickScrollRestore===null)return
  quickResults.scrollTop=quickScrollRestore;quickScrollRestore=null
}
function quickContext(){
  const owner=rightKind==='rtl'?(pinned||current):current
  const projectScopeKey=JSON.stringify([snapshot.projectId,snapshot.snapshotId,snapshot.profileId,snapshot.instanceId??null])
  const selection=selectionContext.value()
  return {relatedTarget:owner?owner.id+' · '+rightKind:null,projectTarget:snapshot.projectId+' · '+snapshot.snapshotId,
    projectScopeKey,relatedScopeKey:JSON.stringify([owner?.id??null,rightKind,pinned?.id??null]),
    specScopeKey:JSON.stringify([current?.id??null,specTabs.current?.id??null]),
    rightScopeKey:JSON.stringify([rightKind,artifactTabs.current?.id??null,pinned?.id??null,selection.primary?.id??null])}
}
function openQuick(scope=lastSearchScope){
  quickOpener=document.activeElement
  if(scope!=='commands')lastSearchScope=scope
  const previous=quickHistory.read(scope)
  quickActiveScope=scope;quickSelected=previous.selected
  quickOffset=previous.offset;quickScrollRestore=previous.scrollTop;quickScope.value=scope;quickInput.value=previous.term
  quickOpen.showModal();quickInput.focus();quickInput.select();searchQuick()
}
function quickButtons(){
  quickOpen.querySelector('[data-prev]').disabled=quickOffset===0
  quickOpen.querySelector('[data-next]').disabled=quickOffset+100>=quickTotal
}
function appendQuickCommands(){
  const context=quickContext()
  const rows=paletteCommands(paneCommands,context,quickInput.value)
  // Put the project-wide search ahead of pane searches in the general palette.
  if(quickActiveScope==='all'&&quickInput.value.trim())rows.sort((a,b)=>Number(b.id==='search.source')-Number(a.id==='search.source'))
  for(const command of rows){
    const button=document.createElement('button')
    button.textContent=command.label+' · '+command.scope+' · '+paletteTarget(command,context)+
      (command.binding?' · '+command.binding:'')+(command.reason?' · '+command.reason:'')
    button.disabled=command.status!=='enabled'
    button.onclick=async()=>{
      const now=quickContext()
      if(!samePaletteTarget(command,context,now)){
        searchQuick();setStatus(quickOpen.querySelector('[role=status]'),'対象が変わりました。操作を選び直してください。');return
      }
      if(paneCommands.describe(command.id,now).status!=='enabled'){searchQuick();return}
      closeQuick()
      await paneCommands.run(command.id,now)
    }
    quickResults.append(button)
  }
  return rows.length
}
function searchQuick(){
  const ticket=++quickTicket, term=quickInput.value,scope=quickScope.value
  const context=quickContext()
  quickOpen.querySelector('[data-context]').textContent=snapshot.projectId+' / '+snapshot.profileId+' / '+snapshot.snapshotId+
    ' · '+(context.relatedTarget||'対象なし')+' · 登録済みの要求・IP・検証パタン・比較ファイルの ID / 名前'
  setStatus(quickOpen.querySelector('[role=status]'),'',{loading:true})
  quickResults.replaceChildren()
  const commands=['all','commands'].includes(scope)&&quickOffset===0?appendQuickCommands():0
  quickTotal=0;quickButtons()
  clearTimeout(quickTimer)
  quickFindRequest?.abort();quickFindRequest=null
  if(scope==='findings'){
    const controller=quickFindRequest=new AbortController()
    quickTimer=setTimeout(()=>void searchQuickFindings(ticket,term,controller),80)
    return
  }
  if(scope==='commands'){
    setStatus(quickOpen.querySelector('[role=status]'),commands+' 件の操作');restoreQuickScroll();return
  }
  quickTimer=setTimeout(()=>worker.postMessage({type:'palette-search',ticket,term,scope,offset:quickOffset}),80)
}
async function searchQuickFindings(ticket,term,controller){
  try{
    if(term.length>128)throw Error('レビュー指摘の検索語は128文字以内で入力してください。')
    const response=await fetch('/api/v1/review-thread-search',{method:'POST',signal:controller.signal,
      headers:{'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes','Content-Type':'application/json'},
      body:JSON.stringify({snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,
        query:term,offset:quickOffset,limit:100})})
    if(!response.ok)throw Error('レビュー指摘を取得できません。')
    const result=await response.json()
    if(controller.signal.aborted||ticket!==quickTicket||!quickOpen.open)return
    if(result.snapshotId!==snapshot.snapshotId||result.profileId!==snapshot.profileId)throw Error('表示版が変更されました。')
    quickTotal=result.total;quickButtons()
    setStatus(quickOpen.querySelector('[role=status]'),'レビュー指摘 '+result.total+' 件')
    for(const thread of result.threads){
      const button=document.createElement('button')
      button.textContent=[thread.id,thread.status,...thread.targetRefs].join(' · ')
      if(quickSelected===thread.id)button.setAttribute('aria-current','true')
      button.onclick=async()=>{
        rememberQuick(thread.id);closeQuick()
        try{await ensureReviewComments();reviewCommentsView.openThread(thread.id)}
        catch(error){$('notice').textContent=error.message}
      }
      quickResults.append(button)
    }
    restoreQuickScroll()
  }catch(error){
    if(!controller.signal.aborted&&ticket===quickTicket)setStatus(quickOpen.querySelector('[role=status]'),error.message)
  }finally{if(quickFindRequest===controller)quickFindRequest=null}
}
quickInput.oninput=()=>{quickOffset=0;quickScrollRestore=null;quickResults.scrollTop=0;rememberQuick();searchQuick()}
quickScope.onchange=()=>{
  rememberQuick(quickSelected);quickActiveScope=quickScope.value
  if(quickActiveScope!=='commands')lastSearchScope=quickActiveScope
  const previous=quickHistory.read(quickScope.value)
  quickSelected=previous.selected;quickInput.value=previous.term;quickOffset=previous.offset;quickScrollRestore=previous.scrollTop;searchQuick()
}
quickOpen.querySelector('[data-prev]').onclick=()=>{quickOffset=Math.max(0,quickOffset-100);quickScrollRestore=0;quickResults.scrollTop=0;rememberQuick();searchQuick()}
quickOpen.querySelector('[data-next]').onclick=()=>{if(quickOffset+100<quickTotal){quickOffset+=100;quickScrollRestore=0;quickResults.scrollTop=0;rememberQuick();searchQuick()}}
quickInput.onkeydown=e=>{
  if(e.isComposing||e.keyCode===229)return
  if(e.key==='Enter'){e.preventDefault();quickResults.querySelector('button:not(:disabled)')?.click()}
}
bindResultListNavigation(quickInput,quickResults,{enabled:()=>quickOpen.open})
quickOpen.addEventListener('keydown',event=>{
  if(event.key==='Escape'&&!event.isComposing&&event.keyCode!==229){
    event.preventDefault();event.stopPropagation();closeQuick()
  }
})
quickOpen.querySelector('[data-close]').onclick=()=>closeQuick()
quickOpen.addEventListener('cancel',()=>rememberQuick(quickSelected))
quickOpen.addEventListener('close',()=>{
  // A queued close event must not cancel a search from an already reopened dialog.
  if(quickOpen.open)return
  clearTimeout(quickTimer);quickTicket++;quickFindRequest?.abort();quickFindRequest=null
  if(document.activeElement===document.body||quickOpen.contains(document.activeElement)){
    const target=quickOpener?.isConnected&&quickOpener!==document.body?quickOpener:$('jump')
    target?.focus()
  }
  quickOpener=null
})
async function openCatalogItem(id,impact=null,knownKind=null){
      const controller=quickIntents.begin()
      let item=db.get(id)||known.get(id)||(impact?{id,kind:'VerificationPattern'}:knownKind?{id,kind:knownKind}:null)
      if(!item)return false
      // Hydration belongs to the navigation intent, including opens from other workbenches.
      try{
        if(snapshot.windowed&&item.kind==='Requirement'&&!loaded.has(id)){
          await fetchWindow(id,controller.signal)
          item=db.get(id)||known.get(id)
          if(item?.kind!=='Requirement')throw Error('要求の仕様を取得できません。')
        }
      }catch(error){
        quickIntents.reportError(controller,error,e=>{$('notice').textContent=e.message})
        return false
      }
      if(controller.signal.aborted)return false
      if(quickOpen.open)closeQuick()
      if(item.kind==='Artifact'){
        ;(item.artifactKind==='spec'?specTabs:artifactTabs).openFile(id);return
      }
      if(item.kind==='Component'){
        const module=item.extensions?.semiconductor?.rtlModule
        if(!module){$('notice').textContent='RTL モジュールが登録されていません。';return}
        const dialog=document.createElement('dialog')
        dialog.className='relation-dialog';dialog.setAttribute('aria-label','RTL 階層')
        const close=document.createElement('button');close.textContent='閉じる';close.onclick=()=>dialog.close()
        const title=document.createElement('strong');title.textContent=item.id+' · '+module
        const panel=document.createElement('div'), launch=document.createElement('button')
        launch.dataset.exploreModule=module;launch.textContent='階層を取得'
        const explorer=document.createElement('div');explorer.className='hierarchy-explorer'
        panel.append(launch,explorer);dialog.append(title,close,panel);document.body.append(dialog)
        setupHierarchy(panel,snapshot.snapshotId,snapshot.session,(artifact,line)=>{
          dialog.close();rightKind='rtl';follow=false;assertions=false
          render();load('rtl',artifact,[],line)
        },snapshot.profileId)
        dialog.onclose=()=>dialog.remove()
        dialog.showModal();launch.click();return
      }
      try{
        let target=item, pattern=null
        if(item.kind==='VerificationPattern'){
          if(snapshot.windowed){
            const response=await fetch(browse+'pattern/'+id,{signal:controller.signal})
            if(!response.ok)throw Error('パタンを取得できません。')
            pattern=await response.json()
          }else pattern=item
          let owner=impact?.requirementId||pattern.requirements?.[0]
          if(impact&&!pattern.requirements?.includes(owner))throw Error('要求とパタンの関連を確認できません。')
          if(!owner){
            if(!snapshot.windowed)owner=reverse([id])[0]?.id
            else{
              const response=await fetch(browse+'reverse/'+id,{signal:controller.signal})
              if(response.ok)owner=(await response.json())[0]
            }
          }
          target=db.get(owner)||known.get(owner)
          if(!target)throw Error('関連する要求がありません。')
        }
        if(controller.signal.aborted)return
        choose(target,controller)
        if(pattern){
          if(snapshot.windowed){
            if(!loaded.has(target.id))await fetchWindow(target.id,controller.signal)
            if(!remotePatterns.get(target.id)?.ids.includes(id)&&
               !await fetchPatternPage(target.id,{pattern:id},controller.signal))return false
          }
          if(controller.signal.aborted||current.id!==target.id)return
          selectedPattern=id;selectedCheckpoint=impact?.checkpointId||pattern.expected[0]?.id||null
          if(impact&&selectedCheckpoint&&itemPosition(pattern.expected,selectedCheckpoint)<0)selectedCheckpoint=null
          leftPattern=!impact;follow=true;rightKind=impact?'pattern':'sva';assertions=!impact;scheduleRender()
          if(impact?.conditionSelection){
            const prior=selectionContext.value().revision
            const context=selectionContext.setCondition(impact.conditionSelection)
            if(context.revision!==prior)publishSelectionContext(context,{originPaneId:'condition',interactionKind:'user'})
          }
        }
        return !controller.signal.aborted
      }catch(error){quickIntents.reportError(controller,error,e=>{$('notice').textContent=e.message});return false}
    }

worker.addEventListener('message',({data})=>{
  if(data?.type!=='palette-search'||data.ticket!==quickTicket||!quickOpen.open)return
  if(data.error){setStatus(quickOpen.querySelector('[role=status]'),'検索索引を取得できません。検索を再試行してください。');return}
  quickTotal=data.total;quickButtons()
  setStatus(quickOpen.querySelector('[role=status]'),'検索結果 '+data.total+' 件'+
    (data.total?' · '+(data.offset+1)+'–'+Math.min(data.offset+100,data.total)+' 件を表示':' · 現在の範囲に一致する登録はありません。'))
  for(const id of data.ids){
    const item=db.get(id)||known.get(id)
    if(!item)continue
    const button=document.createElement('button')
    button.textContent=['開く',item.kind==='Artifact'?item.artifactKind:item.kind,id,item.path||item.title,
      item.kind==='Component'?item.extensions?.semiconductor?.rtlModule:null].filter(Boolean).join(' · ')
    const metadata=paletteResultContext(item,snapshot)
    if(metadata){const detail=document.createElement('small');detail.textContent=metadata;button.append(detail)}
    if(quickSelected===id)button.setAttribute('aria-current','true')
    button.onclick=()=>{rememberQuick(id);openCatalogItem(id)}
    quickResults.append(button)
  }
  restoreQuickScroll()
})
function focusRelatedLink(anchorId){
  const button=mountedLinks?.buttons.get(anchorId)
  button?.focus()
}
async function navigateRelated(step,fromStart=false){
  relatedNavigation?.abort()
  const controller=relatedNavigation=new AbortController(), owner=(pinned||current).id
  const impact=implementation(pinned||current), total=impact.targetCount??impact.targets.length
  if(!total){if(fromStart){render();$('notice').textContent='解決済みのRTL範囲がありません。'}return}
  let offset=impact.remoteId?(impact.offset||0):0, targets=impact.targets
  const candidateMode=candidatePreview&&!impact.followAnchor
  const focused=candidateMode?candidateFocus?.anchor.id||impact.previewAnchor?.id:lastJump?.id
  let scanned=0
  try{
    if(impact.remoteId){
      // undefined means the mounted page cannot prove the next position.
      // null means the entire remaining interval is known to be empty.
      function pageStep(){
        if(!targets.length)return
        let index
        if(!fromStart&&focused){
          const position=targets.findIndex(target=>target.anchor?.id===focused)
          if(position<0)return
          index=position+step
        }else{
          if(step>0?offset!==0:offset+targets.length!==total)return
          index=step>0?0:targets.length-1
        }
        for(;index>=0&&index<targets.length;index+=step){
          const target=targets[index],anchor=target.anchor
          if(!anchor?.valid||target.anyActive===false||candidateMode&&!target.anyProposed)continue
          const kind=db.get(anchor.artifact)?.artifactKind
          if(!kind)return
          if(kind==='rtl')return {anchor,offset}
        }
        if(step>0?offset+targets.length===total:offset===0)return null
      }
      let result=pageStep()
      if(result===undefined){
        const query=new URLSearchParams({direction:String(step),state:candidateMode?'proposed':'all'})
        if(!fromStart&&focused)query.set('anchor',focused)
        let response=await fetch(browse+'impact-step/'+impact.remoteId+'?'+query,{signal:controller.signal})
        if(response.status===404&&query.has('anchor')){
          // A manual source jump may have left the current related ranges.
          // Restart explicitly and tell the user why the position changed.
          query.delete('anchor')
          response=await fetch(browse+'impact-step/'+impact.remoteId+'?'+query,{signal:controller.signal})
          if(!controller.signal.aborted&&(pinned||current).id===owner)
            $('notice').textContent='現在位置は関連範囲に含まれません。関連範囲の端から移動します。'
        }
        if(!response.ok)throw Error('関連範囲を取得できません。')
        result=await response.json()
      }
      if(controller.signal.aborted||(pinned||current).id!==owner||rightKind!=='rtl')return
      if(!result){
        if(fromStart){render();$('notice').textContent='解決済みのRTL範囲がありません。'}
        return
      }
      if(offset!==result.offset){
        const pageResponse=await fetch(browse+'impact/'+impact.remoteId+'?start='+result.offset,{signal:controller.signal})
        if(!pageResponse.ok)throw Error('関連範囲を取得できません。')
        const page=await pageResponse.json()
        if(controller.signal.aborted||(pinned||current).id!==owner||rightKind!=='rtl')return
        impact.targets=page.targets;impact.offset=result.offset
      }
      const anchor=result.anchor
      db.set(anchor.id,anchor)
      linkOffset=result.offset
      const hadLinkFocus=$('links').contains(document.activeElement)
      preserveSpecScroll=true;setMobilePane('right')
      if(candidateMode){candidateFocus={owner,anchor};render()}
      else render(anchor)
      if(hadLinkFocus)focusRelatedLink(anchor.id)
      return true
    }
    const position=fromStart||!focused?-1:impact.positions?
      (impact.positions.get(focused)??-1):targets.findIndex(t=>t.anchor?.id===focused)
    let index=position<0?(step>0?0:targets.length-1):position+step
    const offsets=candidateMode?impact.proposedOffsets:impact.rtlOffsets
    if(offsets){
      // Seek from the original target ordinal even when the current anchor
      // itself is no longer eligible for the chosen navigation mode.
      let lo=0,hi=offsets.length
      const threshold=step>0?index:index+1
      while(lo<hi){
        const mid=(lo+hi)>>>1
        if(offsets[mid]<threshold)lo=mid+1
        else hi=mid
      }
      index=offsets[step>0?lo:lo-1]??-1
    }
    while(true){
      if(controller.signal.aborted||(pinned||current).id!==owner||rightKind!=='rtl')return
      // Large fan-out graphs can contain many unresolved anchors. Let a new
      // selection or cancellation run before scanning the next batch.
      if(scanned&&scanned%256===0){
        await new Promise(resolve=>setTimeout(resolve,0))
        if(controller.signal.aborted||(pinned||current).id!==owner||rightKind!=='rtl')return
      }
      if(index<0||index>=targets.length){
        if(fromStart){render();$('notice').textContent='解決済みのRTL範囲がありません。'}
        return
      }
      const target=targets[index],anchor=target?.anchor
      const eligible=target?.anyActive!==false&&(!candidateMode||target?.anyProposed)
      if(eligible&&anchor?.valid&&db.get(anchor.artifact)?.artifactKind==='rtl'){
        linkOffset=Math.floor(index/100)*100
        const hadLinkFocus=$('links').contains(document.activeElement)
        preserveSpecScroll=true;setMobilePane('right')
        if(candidateMode){candidateFocus={owner,anchor};render()}
        else render(anchor)
        if(hadLinkFocus)focusRelatedLink(anchor.id)
        return true
      }
      index+=step;scanned++
    }
  }catch(error){
    if(controller.signal.aborted||(pinned||current).id!==owner||rightKind!=='rtl')return
    if(!fromStart)throw error
    if(error.name!=='AbortError')$('notice').textContent=error.message
  }
}
// Keep at most the current requirement's two navigation orders. A graph
// refresh invalidates both the anchors and their positions together.
let verificationOrder=null
function localVerificationStep(requirement,mode,kinds,previous,step){
  if(verificationOrder?.owner!==requirement.id||verificationOrder.revision!==graphRevision){
    verificationOrder={owner:requirement.id,revision:graphRevision,panes:new Map()}
  }
  let order=verificationOrder.panes.get(mode)
  if(!order){
    const unique=new Map()
    function add(anchor){
      if(anchor?.valid&&kinds.includes(db.get(anchor.artifact)?.artifactKind))unique.set(anchor.id,anchor)
    }
    for(const pattern of patterns(requirement)){
      for(const anchor of sva(pattern))add(anchor)
      if(mode==='test'){
        for(const trace of outgoing.get(pattern.id+'/realized_by')||[]){
          for(const ref of trace.anchors)add(db.get(ref.anchorId))
        }
      }
    }
    const anchors=[...unique.values()].sort((a,b)=>
      kinds.indexOf(db.get(a.artifact).artifactKind)-kinds.indexOf(db.get(b.artifact).artifactKind)||
      a.artifact.localeCompare(b.artifact)||line(a)-line(b)||
      a.snapshot.span.startColumn-b.snapshot.span.startColumn||a.id.localeCompare(b.id))
    // Reuse the deduplication map for constant-time next/previous lookup.
    anchors.forEach((anchor,index)=>unique.set(anchor.id,index))
    order={anchors,positions:unique}
    verificationOrder.panes.set(mode,order)
  }
  const index=order.positions.get(previous?.id)
  return order.anchors[index===undefined?(step>0?0:order.anchors.length-1):index+step]
}
async function navigateVerification(step){
  relatedNavigation?.abort()
  const controller=relatedNavigation=new AbortController(), owner=current.id, mode=rightKind
  const kinds=mode==='sva'?['sva','checker','coverage']:['test','uvm']
  try{
    let anchor=null
    if(snapshot.windowed){
      const previous=lastJump&&kinds.includes(db.get(lastJump.artifact)?.artifactKind)?lastJump:null
      const previousKind=previous&&db.get(previous.artifact)?.artifactKind
      let order=step>0?kinds:[...kinds].reverse()
      if(previousKind)order=order.slice(order.indexOf(previousKind))
      const available=verificationRanges.get(verificationKey(owner,mode==='test'?'tests':'assertions'))?.stepKinds
      if(available)order=order.filter(kind=>available.has(kind))
      for(const kind of order){
        if(controller.signal.aborted||current.id!==owner||rightKind!==mode)return
        const query=new URLSearchParams({kind,direction:String(step)})
        if(previousKind===kind)query.set('anchor',previous.id)
        let response=await fetch(browse+'verification-step/'+owner+'?'+query,{signal:controller.signal})
        if(response.status===404&&query.has('anchor')){
          query.delete('anchor')
          response=await fetch(browse+'verification-step/'+owner+'?'+query,{signal:controller.signal})
        }
        if(response.status===404)continue
        if(!response.ok)throw Error('検証範囲を取得できません。')
        anchor=await response.json()
        if(anchor)break
      }
    }else{
      anchor=localVerificationStep(current,mode,kinds,lastJump,step)
    }
    if(!anchor||controller.signal.aborted||current.id!==owner||rightKind!==mode)return
    db.set(anchor.id,anchor)
    preserveSpecScroll=true;setMobilePane('right');render(anchor)
    return true
  }catch(error){throw error}
}
const relatedSteps=createRelatedStepQueue({
  context:()=>[navigation,selectionContext.value().revision,current.id,pinned?.id||'',rightKind].join('|'),
  cancel:()=>relatedNavigation?.abort(),
  move:step=>{
    $('related-stepper').querySelector('small').textContent=relatedShortcutHint()
    return rightKind==='rtl'?navigateRelated(step):navigateVerification(step)
  },
  boundary:step=>{
    $('related-stepper').querySelector('small').textContent=
      step>0?'次の関連範囲はありません。':'前の関連範囲はありません。'
  },
  error:error=>{$('notice').textContent=error.message}
})
function stepRelated(step){
  if(rightKind==='rtl')relatedPageRequest?.abort()
  if(!relatedSteps.enqueue(step))$('notice').textContent='関連範囲の移動待ちが上限に達しました。'
}
for(const button of document.querySelectorAll('[data-related-step]'))
  button.onclick=()=>stepRelated(Number(button.dataset.relatedStep))

document.onkeydown=e=>{
  if(e.isComposing||e.keyCode===229||e.getModifierState?.('AltGraph'))return
  selectionLookup.cancel()
  if(e.target.closest('dialog[open]')||document.querySelector('dialog:modal'))return
  const focusPane=paneFocusShortcut(e,{spec:paneCommands.binding('pane.spec'),right:paneCommands.binding('pane.right')})
  if(focusPane){
    void paneCommands.handleKey(e);return
  }
  if(e.altKey&&e.key==='Enter'&&e.target.closest('#rtl')&&openDefinitionPicker(e.target)){
    e.preventDefault();return
  }
  if(e.target.matches('[data-hit]')&&!e.altKey&&!e.ctrlKey&&!e.metaKey){
    const pane=e.target.closest('#spec,#rtl,#verification')
    const rows=pane?mappedRows(pane):[]
    const index=mappedFocusIndex(pane?mappedRowIndex(pane,e.target):-1,rows.length,e.key)
    if(index>=0){
      e.preventDefault()
      rows[index].focus()
      syncMappedTabStop(pane)
      return
    }
  }
  if((e.ctrlKey||e.metaKey)&&!e.shiftKey&&e.key.toLowerCase()==='p'){
    e.preventDefault()
    quickOffset=0;openQuick()
    return
  }
  const historyStep=workspaceHistoryDirection(e,{canBack:pos>0,canForward:pos+1<visits.length})
  if(historyStep){
    e.preventDefault();if(!e.repeat)moveHistory(pos+historyStep);return
  }
  const focusedPane=e.target.closest('#spec,#rtl,#verification')?.id
  const activeScopes=['workbench','project',...(focusedPane?[focusedPane==='spec'?'spec':'right']:[])]
  void paneCommands.handleKey(e,{activeScopes})
  if((e.key==='Enter'||e.key===' ')&&e.target.matches('article[role="button"],.mapped[role="button"]')){
    e.preventDefault()
    e.target.click()
  }
}
$('jump').onchange=e=>choose(db.get(e.target.value),null,'requirementNavigator')
$('back').onclick=()=>moveHistory(pos-1)
$('next').onclick=()=>moveHistory(pos+1)
$('swap').onclick=()=>{swapped=!swapped;render()}
// The live source panes own their tabs, scroll positions and history. The
// panel reads that state after each view change and delegates all commands.
function syncMultiPanePanel(){
  const panel=window.saelMultiPane
  if(!panel||!current)return
  const context={snapshotId:snapshot.snapshotId,profileId:snapshot.profileId}
  const makePane=(id,label,artifactId,viewKind,element,isPinned,isFollowing,controls)=>{
    const tab={artifactId:artifactId||current.id,viewKind,...context}, key=tabKey(tab)
    return {id,label,tabs:[tab],activeTab:key,pinned:isPinned?[key]:[],followMode:isFollowing?'on':'off',
      viewState:{scrollTop:element?.scrollTop||0,scrollLeft:element?.scrollLeft||0},controls}
  }
  const specPane=makePane('L',swapped?'右・仕様':'仕様',specTabs.current?.file.id||mounted.get('spec')?.art,
    specTabs.current||raw?'source':'requirement',$('spec'),!!specTabs.current,!specTabs.current,
    {pin:!!(specTabs.current||mounted.get('spec')?.art),follow:false,maximize:true})
  const rightElement=$('rtl').hidden?$('verification'):$('rtl')
  const rightPane=makePane('R',swapped?'左・比較':'比較',artifactTabs.current?.file.id||mounted.get(rightElement.id)?.art,
    artifactTabs.current?'source':rightKind,rightElement,!!(pinned||artifactTabs.current),follow&&!artifactTabs.current,
    {pin:!!artifactTabs.current||rightKind==='rtl',follow:true,maximize:!threePane})
  const panes=swapped?[rightPane,specPane]:[specPane,rightPane]
  if(threePane)panes.push(makePane('C','検証パタン',selectedPattern||current.id,'pattern',$('compare-patterns'),false,follow,
    {pin:false,follow:false,maximize:false}))
  const bounds=$('workspace').getBoundingClientRect()
  const mode=maxPane?'maximized':threePane?'three':'two'
  const visibleIds=maxPane==='spec'?['L']:maxPane==='right'?(threePane?['R','C']:['R']):panes.map(p=>p.id)
  const ws=createWorkspace({context,panes})
  // createWorkspace normalizes core state. Viewer-only controls describe
  // which native operations are available for each source pane.
  ws.panes=ws.panes.map((p,i)=>({...p,label:panes[i].label,controls:panes[i].controls}))
  Object.assign(ws,{layoutMode:mode,maximizedPaneId:maxPane==='spec'?'L':maxPane==='right'?'R':null,
    visibleIds,layoutWidth:bounds.width,layoutAvailable:threePaneAvailable(bounds.width,bounds.height),
    history:Array(visits.length).fill(null),historyIndex:pos})
  panel.update(ws,null,true)
}
function multiPaneCommand(op,...args){
  const id=args[0]
  if(op==='back'||op==='forward'){moveHistory(pos+(op==='back'?-1:1));return}
  if(op==='swap'){$('swap').onclick();return}
  if(op==='layout'){setThreePane(args[0]>0,true,true);return}
  if(op==='maximize'||op==='restore'){
    const side=op==='restore'?maxPane:id==='L'?'spec':id==='R'?'right':null
    if(!side)return
    maxPane=op==='restore'?null:side
    render();return
  }
  if(op==='follow'&&id==='R'){
    if(args[1]&&artifactTabs.current){artifactTabs.follow();artifactTabs.invalidate()}
    if(follow!==args[1])$('follow').onclick()
    else render()
    return
  }
  if((op==='pin'||op==='unpin')&&id==='L'){
    if(op==='unpin'){specTabs.follow();specTabs.invalidate();render();return}
    const file=mounted.get('spec')?.art
    if(file){specTabs.openFile(file);render()}
    return
  }
  if((op==='pin'||op==='unpin')&&id==='R'){
    if(op==='unpin'&&artifactTabs.current){
      artifactTabs.follow();artifactTabs.invalidate()
      if(pinned)pinned=null
      render();return
    }
    if((op==='pin'&&!pinned)||(op==='unpin'&&pinned))$('pin').onclick()
  }
}
{
  const context={snapshotId:snapshot.snapshotId,profileId:snapshot.profileId}
  const tab=artifactId=>({artifactId,viewKind:'source',snapshotId:context.snapshotId,profileId:context.profileId})
  const key=artifactId=>tabKey(tab(artifactId))
  $('multi-pane-panel').dataset.keepCommandOpen=''
  window.saelMultiPane=mountMultiPanePanel({document,root:$('multi-pane-panel'),
    workspace:createWorkspace({context,panes:[
      {id:'L',tabs:[tab('spec')],activeTab:key('spec')},{id:'R',tabs:[tab('right')],activeTab:key('right')}]}),
    onCommand:multiPaneCommand,
    available:entry=>entry?.snapshotId===snapshot.snapshotId&&entry?.profileId===snapshot.profileId,
    openCurrent:()=>{$('notice').textContent='現行版 '+snapshot.snapshotId+' を表示しています'}})
  syncMultiPanePanel()
}
const narrowViewport=matchMedia('(max-width: 900px)')
function setMobilePane(pane){
  $('workspace').dataset.mobilePane=pane
  sourceLocations.schedule()
  for(const button of document.querySelectorAll('#pane-switch [data-pane]'))
    button.setAttribute('aria-pressed',String($('workspace').dataset.mobileSplit!=='true'&&button.dataset.pane===pane))
}
function goToSourcePane(side){
  if(narrowViewport.matches&&$('workspace').dataset.mobileSplit!=='true')setMobilePane(side)
  return focusSourcePane($(side==='spec'?'spec':$('rtl').hidden?'verification':'rtl'))
}
let shortcutStorage=null
try{shortcutStorage=localStorage}catch{}
const paneCommands=createCommandRegistry({storage:shortcutStorage,
  onError:()=>{$('notice').textContent='操作を完了できませんでした。再試行してください。'}})
installDialogFocusRestoration(document)
for(const [id,label,binding,enabled,execute] of [
  ['search.global','全体検索','Ctrl+Shift+F',()=>!quickOpen.open,()=>{quickOffset=0;openQuick()}],
  ['related.next','次の関連','F8',()=>['rtl','sva','test'].includes(rightKind),()=>stepRelated(1)],
  ['related.previous','前の関連','Shift+F8',()=>['rtl','sva','test'].includes(rightKind),()=>stepRelated(-1)],
  ['popup.close','ポップアップを閉じる','Escape',()=>!!document.querySelector('details[open].command-menu'),()=>{
    const menu=document.querySelector('details[open].command-menu')
    if(menu){menu.open=false;menu.querySelector('summary')?.focus()}
  }]
])paneCommands.register({id,label,scope:'workbench',ariaLabel:label,defaultBinding:binding,
  palette:id.startsWith('related.'),target:id.startsWith('related.')?'related':null,
  repeatable:id.startsWith('related.'),
  disabledReason:'RTL・SVA・テストコードの比較時に利用できます。',enabledPredicate:enabled,execute})
for(const [side,label,binding] of [['spec','仕様へ','Ctrl+Alt+1'],['right','比較へ','Ctrl+Alt+2']]){
  paneCommands.register({id:'pane.'+side,label,scope:'workbench',ariaLabel:label,
    defaultBinding:binding,palette:true,target:side,enabledPredicate:()=>true,execute:()=>goToSourcePane(side)})
  $('focus-'+side).onclick=()=>void paneCommands.run('pane.'+side)
}
paneCommands.register({id:'search.commands',label:'コマンドパレット',scope:'workbench',ariaLabel:'コマンドパレット',
  defaultBinding:'Ctrl+K',enabledPredicate:()=>!quickOpen.open,execute:()=>openQuick('commands')})
// Reuse the existing controls so palette navigation follows the same workflow
// and permission checks as the toolbar. Actions that commit or send are excluded.
for(const [id,label,control,target] of [
  ['workflow','作業ナビを開く','workflow-navigator-open',null],
  ['review','関連付けレビューを開く','review-open',null],
  ['changes','版を比較・影響を確認','diff-open','project'],
  ['patterns','検証パタン一覧を開く','pattern-catalog-open',null],
  ['relations','関連マップを開く','relation-map',null],
  ['layout','左右・上下分割を切り替える','split-orientation',null],
  ['swap','仕様と比較対象の位置を交換','swap',null],
  ['pin','比較対象を固定・解除','pin','right']
]){
  const element=$(control)
  if(!element)continue
  paneCommands.register({id:'workbench.'+id,label,ariaLabel:label,scope:'workbench',target,palette:true,
    disabledReason:'現在の表示では利用できません。対応する対象を開いてください。',
    enabledPredicate:()=>!element.disabled&&!element.hidden&&element.getAttribute('aria-disabled')!=='true',
    execute:()=>element.click()})
}
const searchOpenButton=document.createElement('button')
searchOpenButton.textContent='検索を開く';searchOpenButton.onclick=()=>openQuick()
$('ai-open').before(searchOpenButton)
const commandPaletteButton=document.createElement('button')
commandPaletteButton.textContent='コマンドパレット';commandPaletteButton.onclick=()=>openQuick('commands')
$('ai-open').before(commandPaletteButton)
const shortcutSettings=document.createElement('fieldset')
shortcutSettings.className='pane-shortcut-settings'
const shortcutMenu=document.createElement('details'),shortcutSummary=document.createElement('summary')
shortcutMenu.className='command-menu'
shortcutSummary.textContent='移動キー設定'
shortcutMenu.append(shortcutSummary,shortcutSettings)
const shortcutLegend=document.createElement('legend')
shortcutLegend.textContent='比較ビューの操作キー'
shortcutSettings.append(shortcutLegend)
function refreshPaneShortcuts(){
  for(const side of ['spec','right']){
    const binding=paneCommands.binding('pane.'+side),button=$('focus-'+side)
    if(binding)button.setAttribute('aria-keyshortcuts',binding.replace('Ctrl','Control'))
    else button.removeAttribute('aria-keyshortcuts')
    button.title=(side==='spec'?'仕様原文':'比較対象')+'へフォーカス'+(binding?' ('+binding+')':'')
  }
}
function relatedShortcutHint(){
  return ['related.next','related.previous'].map(id=>paneCommands.binding(id)).filter(Boolean).join(' / ')||'移動キー未設定'
}
for(const [side,label] of [['spec','仕様'],['right','比較対象']]){
  const field=document.createElement('label'),select=document.createElement('select')
  field.append(label+' ')
  select.add(new Option('無効',''))
  for(let n=1;n<=4;n++)select.add(new Option('Ctrl+Alt+'+n,'Ctrl+Alt+'+n))
  select.value=paneCommands.binding('pane.'+side)||''
  select.onchange=()=>{
    const result=paneCommands.setBinding('pane.'+side,select.value||null)
    if(!result.ok){
      select.value=paneCommands.binding('pane.'+side)||''
      $('notice').textContent='移動キーを設定できませんでした。重複または保存設定を確認してください。'
    }
    refreshPaneShortcuts()
  }
  field.append(select);shortcutSettings.append(field)
}
// Use the same registry for toolbar commands and personal shortcut settings.
for(const [id,label,choices] of [
  ['search.global','全体検索',['Ctrl+Shift+F','Ctrl+Shift+G','Ctrl+Alt+F','Ctrl+Alt+G']],
  ['related.next','次の関連',['F7','F8','F9','Shift+F7','Shift+F8','Shift+F9']],
  ['related.previous','前の関連',['F7','F8','F9','Shift+F7','Shift+F8','Shift+F9']]
]){
  const field=document.createElement('label'),select=document.createElement('select')
  field.append(label+' ')
  select.add(new Option('無効',''))
  const currentBinding=paneCommands.binding(id)
  for(const binding of new Set([...choices,...(currentBinding?[currentBinding]:[])]))select.add(new Option(binding,binding))
  select.value=currentBinding||''
  select.onchange=()=>{
    const result=paneCommands.setBinding(id,select.value||null)
    if(!result.ok){
      select.value=paneCommands.binding(id)||''
      $('notice').textContent='操作キーを設定できませんでした。重複または保存設定を確認してください。'
    }
    $('related-stepper').querySelector('small').textContent=relatedShortcutHint()
  }
  field.append(select);shortcutSettings.append(field)
}
$('work-extra').append(shortcutMenu)
refreshPaneShortcuts()
$('related-stepper').querySelector('small').textContent=relatedShortcutHint()
function setCompactScroll(enabled,remember=false){
  const workspace=$('workspace')
  workspace.dataset.compareScroll=String(enabled)
  $('mobile-scroll').setAttribute('aria-pressed',String(enabled))
  $('desktop-compare-scroll').setAttribute('aria-pressed',String(enabled))
  const separator=workspace.querySelector('input[role=separator]')
  if(separator)separator.inert=enabled&&!narrowViewport.matches
  if(enabled){
    workspace.tabIndex=0
    workspace.setAttribute('aria-label','比較ペインの横スクロール')
  }else{
    workspace.removeAttribute('tabindex')
    workspace.removeAttribute('aria-label')
    workspace.scrollLeft=0
  }
  if(remember)try{localStorage.setItem(mobileSplitKey+':scroll',String(enabled))}catch{}
}
function setMobileSplit(enabled){
  $('workspace').dataset.mobileSplit=String(enabled)
  $('mobile-split').setAttribute('aria-pressed',String(enabled))
  $('mobile-orientation').hidden=!enabled
  $('mobile-scroll').hidden=!enabled
  if(!enabled)setCompactScroll(false)
  setMobilePane($('workspace').dataset.mobilePane||'spec')
  window.dispatchEvent(new Event('sael:split-measure'))
}
const mobileSplitKey='sael:compact-compare:'+snapshot.projectId+':'+snapshot.profileId
$('mobile-split').onclick=()=>{
  const enabled=$('workspace').dataset.mobileSplit!=='true'
  setMobileSplit(enabled)
  if(enabled&&!$('workspace').classList.contains('stacked')){
    try{setCompactScroll(localStorage.getItem(mobileSplitKey+':scroll')==='true')}catch{}
  }
  try{localStorage.setItem(mobileSplitKey,String(enabled))}catch{}
}
$('mobile-orientation').onclick=()=>$('split-orientation').click()
$('desktop-compare-scroll').onclick=()=>{
  const enabled=$('workspace').dataset.compareScroll!=='true'
  setCompactScroll(enabled)
  window.dispatchEvent(new Event('sael:split-measure'))
  fitCompactWorkspace()
}
$('mobile-scroll').onclick=()=>{
  const enabled=$('workspace').dataset.compareScroll!=='true'
  if(enabled&&$('workspace').classList.contains('stacked'))$('split-orientation').click()
  setCompactScroll(enabled,true)
  window.dispatchEvent(new Event('sael:split-measure'))
}
window.addEventListener('sael:split-orientation',()=>{
  const stacked=$('workspace').classList.contains('stacked')
  $('mobile-orientation').textContent=stacked?'左右分割':'上下分割'
  if(stacked&&$('workspace').dataset.compareScroll==='true')setCompactScroll(false)
})
for(const button of document.querySelectorAll('#pane-switch [data-pane]'))
  button.onclick=()=>{
    setMobileSplit(false);setMobilePane(button.dataset.pane)
    try{localStorage.setItem(mobileSplitKey,'false')}catch{}
  }
$('nav-collapse').onclick=()=>setNavCollapsed(!$('nav-collapse').closest('nav').classList.contains('compact'),true)
function setNavCollapsed(collapsed,remember=false){
  const button=$('nav-collapse')
  button.closest('nav').classList.toggle('compact',collapsed)
  button.setAttribute('aria-expanded',String(!collapsed))
  button.textContent=collapsed?'関連バーを展開する':'関連バーを折り畳む'
  if(remember)try{localStorage.setItem('sael:nav:'+snapshot.projectId,String(collapsed))}catch{}
}
try{setNavCollapsed(localStorage.getItem('sael:nav:'+snapshot.projectId)==='true')}catch{}
function narrowNavigation(){
  if(narrowViewport.matches)setNavCollapsed(true)
  else{
    let collapsed=false
    try{collapsed=localStorage.getItem('sael:nav:'+snapshot.projectId)==='true'}catch{}
    setNavCollapsed(collapsed)
  }
}
narrowViewport.addEventListener('change',narrowNavigation)
if(narrowViewport.matches)narrowNavigation()
const themeKey='sael:theme:'+snapshot.projectId
setupSourceDensity($('theme').parentElement,{project:snapshot.projectId,profile:snapshot.profileId})
function applyTheme(light){
  document.body.classList.toggle('light',light)
  $('theme').textContent=light?'☾ ダーク':'☼ ライト'
}
try{applyTheme(localStorage.getItem(themeKey)==='light')}catch{}
$('theme').onclick=()=>{
  const light=!document.body.classList.contains('light')
  applyTheme(light)
  try{localStorage.setItem(themeKey,light?'light':'dark')}catch{}
}
$('left-pattern').onclick=()=>{
  leftRtlFollow=false;leftRtlAnchor=null;leftRtlRanges=[];leftRtlPreviewOwner=null
  leftPattern=!leftPattern
  specTabs.follow();specTabs.invalidate()
  if(leftPattern){
    follow=true;selectedPattern=null;selectedCheckpoint=null
    if(!artifactTabs.current&&rightKind!=='evidence'){rightKind='sva';assertions=true}
  }
  render()
}
async function selectCatalogPattern(id,owner){
  if(current?.id!==owner)return false
  cancelNavigation()
  const controller=new AbortController(), intent=navigation
  linkRequest=controller
  if(snapshot.windowed&&!await fetchPatternPage(owner,{pattern:id},controller.signal))return false
  if(controller.signal.aborted||current?.id!==owner||navigation!==intent)return false
  selectedPattern=id;selectedCheckpoint=null;patternKey=null
  publishSelectionContext(selectionContext.pane('verification','VerificationPattern',id))
  if(!leftPattern){artifactTabs.follow();artifactTabs.invalidate();rightKind='pattern';assertions=false}
  else {rightKind='sva';assertions=true}
  patternOffset=remotePatterns.get(owner)?.offset??Math.floor(Math.max(0,patterns(current).findIndex(p=>p.id===id))/patternPageSize)*patternPageSize
  preserveSpecScroll=true;render()
  requestAnimationFrame(()=>{
    if(current?.id!==owner||selectedPattern!==id)return
    const pane=$(leftPattern?'spec':'verification')
    const index=pane.querySelector('.pattern-index')
    if(index){
      const button=index.querySelector('button[data-id="'+CSS.escape(id)+'"]')
      if(!button)return
      const row=button.closest('tr'), view=index.getBoundingClientRect(), box=row.getBoundingClientRect()
      if(box.top<view.top||box.bottom>view.bottom)index.scrollTop+=box.top-view.top-view.height/3
      button.focus({preventScroll:true})
      return
    }
    const card=pane.querySelector('.pattern-card[data-id="'+CSS.escape(id)+'"]')
    if(!card)return
    card.tabIndex=-1;card.focus({preventScroll:true})
    pane.scrollTop+=card.getBoundingClientRect().top-pane.getBoundingClientRect().top
  })
  return true
}
bindLazyButton($('pattern-catalog-open'),async()=>{
  const {setupPatternCatalog}=await import('../features/verification-plan/pattern-catalog.mjs')
  setupPatternCatalog($('pattern-catalog-open'),{snapshot,owner:()=>current?.id,select:selectCatalogPattern})
},error=>{$('notice').textContent='検証パタン一覧を開けませんでした。再試行してください。'})
$('compare-preset').onchange=async e=>{
  const preset=comparePresets[e.target.value]
  if(!preset)return
  if(preset.leftRtl){
    const anchor=implementation(current).followAnchor
    artifactTabs.follow();artifactTabs.invalidate()
    leftPattern=false;rightKind=preset.rightKind;raw=true;follow=true;assertions=rightKind==='sva';pinned=null
    leftRtlFollow=true;leftRtlAnchor=anchor||null;leftRtlRanges=[];leftRtlJumpId=null;leftRtlPreviewOwner=null
    cancelNavigation()
    preserveSpecScroll=false;preserveRightScroll=false
    specTabs.follow();specTabs.invalidate()
    render()
    return
  }
  // Switching a preset resumes the selected requirement's linked sources.
  // Manual file tabs remain open and can be selected again.
  specTabs.follow();specTabs.invalidate()
  artifactTabs.follow();artifactTabs.invalidate()
  leftRtlFollow=false;leftRtlAnchor=null;leftRtlRanges=[];leftRtlPreviewOwner=null
  leftPattern=preset.leftPattern;rightKind=preset.rightKind
  raw=true;follow=true;assertions=rightKind==='sva';pinned=null
  cancelNavigation()
  preserveSpecScroll=false;preserveRightScroll=false
  render()
}
$('source').onclick=()=>{leftPattern=false;leftRtlFollow=false;leftRtlAnchor=null;leftRtlRanges=[];leftRtlPreviewOwner=null;specTabs.follow();specTabs.invalidate();raw=!raw;render()}
$('source-format').onclick=()=>{
  formattedMarkdown=!formattedMarkdown
  specTabs.invalidate()
  cancelSourceLoad('spec')
  mounted.delete('spec')
  render()
}
$('pin').onclick=()=>{
  if(pinned)pinned=null
  else pinned=rightKind==='rtl'&&!follow?(lastFollowedRtlOwner||current):current
  render()
}
$('candidate-preview').onclick=()=>{
  candidateFocus=null
  candidatePreview=!candidatePreview
  if(candidatePreview){
    explicitRTL=null
    explicitSVA=null
    if(narrowViewport.matches)setMobilePane('right')
  }
  render()
}
$('follow').onclick=()=>{
  selectionSync=false
  follow=!follow
  // In-flight source loads may enqueue centering after the current queue was
  // canceled. Invalidate their captured epochs on either toggle direction.
  for(const id of ['spec','rtl','verification']){
    paneCenterEpochs.set(id,(paneCenterEpochs.get(id)||0)+1)
    centerPane.cancel($(id))
  }
  if(!follow){
    // Follow and pin are independent. Turning tracking off must retain the
    // explicitly pinned requirement until the user unpins it.
    preserveSpecScroll=true;preserveRTLScroll=true;preserveRightScroll=true
    render();return
  }
  // Resume on the next selection without moving either pane.
  selectionContext.paneView('rtl',{follow:true,pinned:!!pinned})
  selectionContext.paneView('verification',{follow:true,pinned:false})
  recordView(lastJump)
  $('follow').classList.add('on');$('follow').textContent='承認リンク追従 ON'
  $('follow').setAttribute('aria-pressed','true')
}
$('rtl-sync-mode').onchange=e=>{
  if(pinned)return
  const mode=e.target.value, wantFollow=mode==='S02'
  if(follow!==wantFollow)$('follow').onclick()
  selectionSync=mode==='S01'
  render()
  persistWorkspace()
}
function selectRightKind(kind,restoreComparison=false,redraw=true){
  publishSelectionContext(selectionContext.mode(kind))
  paneCenterEpochs.set('spec',(paneCenterEpochs.get('spec')||0)+1)
  centerPane.cancel($('spec'))
  artifactTabs.follow();artifactTabs.invalidate()
  rightKind=kind;assertions=kind==='sva';cancelNavigation()
  preserveSpecScroll=true
  if(kind==='pattern')preserveRightScroll=true
  const restore=restoreComparison&&kind==='rtl'&&explicitRTL?.owner===(pinned||current).id?
    explicitRTL.anchor:undefined
  if(redraw)render(restore)
  selectionKeepers[0].preserveScroll()
}
$('right-kind').onchange=e=>selectRightKind(e.target.value)
$('open-related-patterns').onclick=()=>selectRightKind('pattern')
$('pattern-back').onclick=()=>{artifactTabs.follow();artifactTabs.invalidate();rightKind='pattern';assertions=false;preserveSpecScroll=true;preserveRightScroll=true;render()}
const splitKey='sael:split:'+encodeURIComponent(snapshot.projectId||'local')+':'+encodeURIComponent(snapshot.profileId||'default')
const splitLayout=setupSplitLayout($('workspace'),document.querySelector('#workspace > input'),splitKey,$('split-orientation'))
window.addEventListener('pagehide',splitLayout.flushSave)
{
  const context={projectId:snapshot.projectId,profileId:snapshot.profileId,snapshotId:snapshot.snapshotId,
    ...(snapshot.instanceId?{instanceId:snapshot.instanceId}:{})}
  const key=workspaceStorageKey(context.projectId,context.profileId,context.instanceId)
  let raw=null,stored
  try{
    raw=JSON.parse(sessionStorage.getItem(key)||localStorage.getItem(key)||'null')
    if(!raw)stored={status:'missing'}
    else if(raw.panes?.some(p=>Array.isArray(p?.tabs))||raw.updatedAt!==undefined){
      const restored=restoreWorkspaceState(raw,context,[context.snapshotId])
      stored={status:restored.diagnostics.some(d=>['corrupt','project-mismatch','profile-mismatch','instance-mismatch','format-version','context-unknown'].includes(d.code))?'invalid':'ok',
        state:restored.state,diagnostics:restored.diagnostics}
    }else{
      const legacy=readWorkspaceMetadata(localStorage,context)
      if(legacy.status==='ok'){
        const s=legacy.state
        stored={status:'ok',state:{...s,filters:{rightKind:s.rightKind,selectionId:s.selectionId,
          follow:s.panes[1].follow,pinned:s.panes[1].pinned},
          navigatorState:{open:!s.navigatorState.collapsed,width:240},drawerState:{open:false},
          panes:s.panes.map((p,i)=>({id:i?'right':'left',activeTab:p.manual?p.artifactId:null,
            tabs:p.manual&&p.artifactId?[{id:p.artifactId,snapshotId:context.snapshotId,
              profileId:context.profileId,status:'ready',viewState:{scroll:{top:p.viewState.scrollTop}}}]:[]}))}}
      }else stored=legacy
    }
  }catch{stored={status:'invalid'}}
  const saver=createLayoutSaver({setItem:(k,v)=>sessionStorage.setItem(k,v)},detail=>
    window.dispatchEvent(new CustomEvent('sael:layout-save-failed',{detail})))
  let workspaceAccess=true
  window.addEventListener('sael:permission-revoked',()=>{
    workspaceAccess=false;saver.discard()
    restoreAccessController?.abort()
    try{sessionStorage.removeItem(key)}catch{}
  })
  let restoringWorkspace=stored.status==='ok'
  const unavailable=new Map()
  let savedHistory=stored.state?.context?.snapshotId===context.snapshotId?
    stored.state?.history?.filter(id=>typeof id==='string')||[]:[]
  const historyMenu=document.createElement('details'),historySummary=document.createElement('summary')
  historyMenu.className='command-menu';historySummary.textContent='保存した履歴'
  historyMenu.append(historySummary)
  const historyList=document.createElement('div');historyList.className='command-popup';historyMenu.append(historyList)
  $('work-extra').append(historyMenu)
  function showSavedHistory(){
    historyList.replaceChildren()
    historyMenu.hidden=savedHistory.length<2
    for(const id of [...savedHistory].reverse()){
      const button=document.createElement('button');button.textContent=id
      button.onclick=async()=>{
        relatedNavigation?.abort()
        const controller=relatedNavigation=new AbortController(), intent=navigation
        const active=()=>!controller.signal.aborted&&navigation===intent&&!accessRevoked
        try{
          if(!known.has(id)&&snapshot.windowed)await fetchWindow(id,controller.signal)
          if(!active())return
          const item=known.get(id)||db.get(id)
          if(item?.kind!=='Requirement')throw Error('履歴の仕様を取得できません。')
          historyMenu.open=false;choose(item);render()
        }catch(error){if(active()&&error.name!=='AbortError')$('notice').textContent=error.message}
        finally{if(relatedNavigation===controller)relatedNavigation=null}
      }
      historyList.append(button)
    }
  }
  showSavedHistory()
  function tabRecord(tab){
    let tabSnapshot=context.snapshotId,profile=context.profileId
    try{const scope=JSON.parse(tab.id);tabSnapshot=scope[0];profile=scope[1]}catch{}
    return {id:tab.file.id,snapshotId:tabSnapshot,profileId:profile,
      ...(context.instanceId?{instanceId:context.instanceId}:{}),
      viewState:sourceTabViewState(tab.line,tab.scroll)}
  }
  document.documentElement.dataset.snapshotId=context.snapshotId
  document.documentElement.dataset.workspaceState=stored.status
  if(stored.diagnostics?.some(d=>d.code==='field'))
    $('notice').textContent='保存設定の一部が破損していたため、既定値を適用しました。'
  let workspaceScrollTimer=0
  let lastWorkspaceFocus=stored.state?.context?.snapshotId===context.snapshotId
    ?workspacePaneFocus(stored.state?.paneFocus):null
  persistWorkspace=()=>{
    clearTimeout(workspaceScrollTimer);workspaceScrollTimer=0
    if(restoringWorkspace||!workspaceAccess)return
    const {ratio,stacked}=splitLayout.getState()
    const panes=[specTabs,artifactTabs].map((manager,i)=>{
      const saved=manager.serialize(),tabs=saved.tabs.map(tabRecord)
      for(const tab of unavailable.get(i)||[])if(!tabs.some(t=>t.id===tab.id))tabs.push(tab)
      return {id:i?'right':'left',tabs,activeTab:manager.current?.file.id||null}
    })
    const recent=recentWorkspaceHistory(savedHistory,visits.map(v=>v.current?.id),current?.id)
    if(JSON.stringify(recent)!==JSON.stringify(savedHistory)){
      savedHistory=recent;showSavedHistory()
    }
    const candidate={formatVersion:1,projectId:context.projectId,context,
      paneRatios:[ratio,100-ratio],layoutMode:stacked?'stacked':'split',panes,paneFocus:lastWorkspaceFocus,
      filters:{rightKind,selectionId:current?.id,follow,selectionSync,pinned:!!pinned,...(pinned?{pinnedId:pinned.id}:{})},
      navigatorState:{open:$('navigator-toggle').getAttribute('aria-expanded')==='true',width:workNav?.getWidth()??240},
      drawerState:{open:!$('trace-dock-body').hidden},history:savedHistory,updatedAt:new Date().toISOString()}
    const safe=restoreWorkspaceState(candidate,context,[context.snapshotId]).state
    saver.schedule(key,JSON.stringify(safe))
  }
  // Scrolling can emit many events per frame. Build and validate the full
  // workspace only after scrolling settles, just as storage writes are coalesced.
  function queueWorkspaceScroll(){
    if(restoringWorkspace)return
    clearTimeout(workspaceScrollTimer)
    workspaceScrollTimer=setTimeout(persistWorkspace,300)
  }
  window.addEventListener('sael:split-settled',persistWorkspace)
  window.addEventListener('sael:workspace-navigation-changed',persistWorkspace)
  for(const id of ['spec','rtl','verification'])$(id).addEventListener('scroll',queueWorkspaceScroll,{passive:true})
  for(const id of ['spec','rtl','verification'])$(id).addEventListener('focusin',event=>{
    const focus=workspacePaneFocus({pane:id,id:event.target.id})
    if(focus&&JSON.stringify(focus)!==JSON.stringify(lastWorkspaceFocus)){
      lastWorkspaceFocus=focus;persistWorkspace()
    }
  })
  new MutationObserver(persistWorkspace).observe($('trace-dock-body'),{attributes:true,attributeFilter:['hidden']})
  for(const id of ['spec-tabs','artifact-tabs'])new MutationObserver(persistWorkspace)
    .observe($(id),{childList:true,subtree:true})
  window.addEventListener('pagehide',()=>{if(workspaceScrollTimer)persistWorkspace();saver.flush()})
  function offerWorkspaceRecovery(){
    workspaceAccess=false
    const panel=document.createElement('aside')
    panel.setAttribute('role','status')
    panel.append('保存した作業位置を保持しています。復元を再試行するか、現在の位置で置き換えてください。 ')
    const retry=document.createElement('button');retry.textContent='復元を再試行'
    retry.onclick=()=>location.reload()
    const replace=document.createElement('button');replace.textContent='現在の位置を保存'
    replace.onclick=()=>{
      if(accessRevoked)return
      workspaceAccess=true;panel.remove();persistWorkspace()
    }
    panel.append(retry,replace);$('workspace').before(panel)
  }
  if(stored.status==='ok'&&(!linkState.has('req')||linkState.get('req')===stored.state.filters?.selectionId)){
    const state=stored.state
    ;(async()=>{
      const access=new AbortController(), intent=navigation
      let released=false, restoredWorkspace=false
      restoreAccessController=access
      for(const event of ['pointerdown','keydown','wheel','touchstart'])
        document.addEventListener(event,()=>access.abort(),{capture:true,passive:true,signal:access.signal})
      try{
        // A saved workspace may outlive the session that authorized it.
        const params=new URLSearchParams({profile:context.profileId})
        const response=await fetch('/api/v1/snapshots/current?'+params,{
          signal:access.signal,cache:'no-store',headers:{'X-SAEL-Session':snapshot.session||''}})
        if(response.status===401||response.status===403){
          window.dispatchEvent(new Event('sael:permission-revoked'));return
        }
        const verified=await response.json()
        if(!response.ok||verified.data?.snapshotId!==context.snapshotId||
            verified.data?.profileId!==context.profileId){
          if(!access.signal.aborted)$('notice').textContent='保存したワークスペースの版を確認できません。'
          return
        }
        const sameSnapshot=state.context?.snapshotId===context.snapshotId
        const selectionId=sameSnapshot?state.filters?.selectionId:null
        const pinId=sameSnapshot?workspacePinnedId(state.filters):null
        if(selectionId&&!known.has(selectionId)&&snapshot.windowed)await fetchWindow(selectionId,access.signal)
        if(pinId&&pinId!==selectionId&&!known.has(pinId)&&snapshot.windowed){
          try{await fetchWindow(pinId,access.signal)}catch{
            if(!access.signal.aborted)$('notice').textContent='固定した要求を取得できませんでした。'
          }
        }
        if(!workspaceAccess||accessRevoked||access.signal.aborted||navigation!==intent)return
        splitLayout.setOrientation(state.layoutMode==='stacked')
        splitLayout.setRatio(state.paneRatios[0]);stackedView=splitLayout.isStacked()
        restoredNavigatorOpen=state.navigatorState.open
        restoredNavigatorWidth=state.navigatorState.width
        const missing=[]
        const managers=[specTabs,artifactTabs]
        for(const [i,pane] of state.panes.entries()){
          const ready=[]
          for(const tab of pane.tabs||[]){
            const file=filesById.get(tab.id)
            if(tab.status!=='ready'||!file){missing.push({i,tab,file});continue}
            const position=sourceTabPosition(tab.viewState),id=JSON.stringify([context.snapshotId,context.profileId,file.id])
            ready.push({id,file:{id:file.id,path:file.path,hash:file.hash,artifactKind:file.artifactKind,lines:file.lines},
              ...position})
          }
          const active=ready.find(t=>t.file.id===pane.activeTab)?.id||null
          managers[i].restore({active,tabs:ready,snapshot:context.snapshotId})
        }
        if(missing.length){
          const banner=document.createElement('aside')
          banner.setAttribute('aria-label','利用できないワークスペースのタブ')
          $('workspace').before(banner)
          for(const {i,tab,file} of missing){
            if(!unavailable.has(i))unavailable.set(i,[])
            unavailable.get(i).push(tab)
            const row=document.createElement('p')
            row.textContent=tab.id+' · 旧版または利用不可 '
            const remove=()=>{unavailable.set(i,(unavailable.get(i)||[]).filter(t=>t!==tab));row.remove();persistWorkspace()}
            if(file){
              const open=document.createElement('button');open.textContent='現行版へ切替'
              open.onclick=()=>{
                const replacement=switchWorkspaceTabToCurrent({...tab,status:'unavailable'},context,true)
                if(!replacement)return
                managers[i].openFile(replacement.id);render();remove()
              }
              row.append(open)
            }
            const close=document.createElement('button');close.textContent='保存対象から外す';close.onclick=remove
            row.append(close);banner.append(row)
          }
        }
        // Choosing the restored item cancels navigation. Release this guard first.
        if(restoreAccessController===access)restoreAccessController=null
        released=true
        access.abort()
        const item=known.get(selectionId)||db.get(selectionId)
        if(item?.kind==='Requirement'){
          choose(item,null,'workspaceRestore','restore')
          if(['rtl','spec','pattern','sva','log','test','evidence','impact'].includes(state.filters?.rightKind))
            rightKind=state.filters.rightKind
          follow=state.filters?.follow===true
          selectionSync=!follow&&state.filters?.selectionSync===true
          const pin=known.get(pinId)||db.get(pinId)
          pinned=pin?.kind==='Requirement'?pin:null
          render()
          const focus=sameSnapshot?workspacePaneFocus(state.paneFocus):null
          const focusTarget=focus&&document.getElementById(focus.id)
          if(focusTarget&&$(focus.pane).contains(focusTarget)&&document.activeElement===document.body)
            focusTarget.focus({preventScroll:true})
          // Manual tabs restore their source line and relative offset when
          // their content mounts. A second absolute scroll would overwrite it.
        }
        if(state.drawerState?.open&&$('trace-dock-body').hidden){
          const toggle=document.querySelector('[data-trace-toggle]')
          if(toggle&&!toggle.disabled&&toggle.getAttribute('aria-expanded')!=='true')toggle.click()
        }
        restoredWorkspace=true
      }catch{if(released||!access.signal.aborted)$('notice').textContent='保存したワークスペースを復元できませんでした。'}
      finally{
        access.abort()
        if(restoreAccessController===access)restoreAccessController=null
        restoringWorkspace=false
        // A failed or interrupted restore must not overwrite the saved session
        // through subsequent layout observers or pagehide.
        if(!restoredWorkspace&&!accessRevoked&&workspaceAccess){
          offerWorkspaceRecovery()
        }
      }
    })()
  }else if(stored.status==='invalid'||stored.status==='unavailable'||stored.status==='foreign'){
    restoringWorkspace=false
    $('notice').textContent='保存したワークスペースを復元できません。現行版を表示します。'
    // Observers must not replace a damaged or foreign manifest implicitly.
    offerWorkspaceRecovery()
  }else restoringWorkspace=false
}
if(linkState.get('rev')===snapshot.snapshotId&&linkState.has('req')){
  splitLayout.setOrientation(linkState.get('layout')==='stacked')
}
stackedView=splitLayout.isStacked()
// Keep the compact display choice across viewport changes. The orientation is
// changed only by an explicit action or a restored workspace.
let compactCompare=true,compactScroll=false
try{
  compactCompare=localStorage.getItem(mobileSplitKey)!=='false'
  compactScroll=localStorage.getItem(mobileSplitKey+':scroll')==='true'
}catch{}
setMobileSplit(compactCompare)
if(compactCompare&&compactScroll&&!stackedView&&!linkState.has('layout'))setCompactScroll(true)
// Offer stacked comparison when the available width is insufficient. Keep the
// user's current layout and both pane positions until they choose an alternative.
function fitCompactWorkspace(){
  const workspace=$('workspace'),style=getComputedStyle(workspace)
  const available=workspace.clientWidth-(parseFloat(style.paddingLeft)||0)-(parseFloat(style.paddingRight)||0)
  const hint=$('compact-layout-hint')
  hint.hidden=stackedView||available<=0||!!splitPaneWidths(available)||workspace.dataset.compareScroll==='true'
  hint.title='比較ペインの幅が不足しています。上下分割に切り替えます。'
  const scroll=$('desktop-compare-scroll')
  scroll.hidden=narrowViewport.matches||stackedView||(hint.hidden&&workspace.dataset.compareScroll!=='true')
  scroll.textContent=workspace.dataset.compareScroll==='true'?'横スクロールを解除':'左右を横スクロール'
  if(workspace.dataset.compareScroll==='true'&&!narrowViewport.matches&&!stackedView&&available>=728)setCompactScroll(false)
}
$('compact-layout-hint').onclick=()=>{
  if(stackedView||$('compact-layout-hint').disabled)return
  splitLayout.setOrientation(true,true)
  stackedView=splitLayout.isStacked()
  if(narrowViewport.matches&&$('workspace').dataset.mobileSplit!=='true')setMobileSplit(true)
  fitCompactWorkspace()
  if(current&&!restoring)recordView(lastJump)
  const destination=narrowViewport.matches?$('mobile-orientation'):$('split-orientation')
  destination.focus()
}
window.addEventListener('sael:split-orientation',()=>requestAnimationFrame(fitCompactWorkspace))
new ResizeObserver(fitCompactWorkspace).observe($('workspace'))
window.addEventListener('resize',fitCompactWorkspace)
fitCompactWorkspace()
$('split-orientation').addEventListener('click',()=>{
  stackedView=splitLayout.isStacked()
  if(stackedView&&$('workspace').dataset.compareScroll==='true')setCompactScroll(false)
  if(current&&!restoring)recordView(lastJump)
})
setupCompareLayout(document.querySelector('#workspace > section:nth-of-type(2)'),
  'sael:compare-ratio:'+snapshot.projectId+':'+snapshot.profileId)
const threeButton=$('three-pane')
function setThreePane(enabled,redraw=true,restoreKind=false){
  if(enabled===threePane)return
  threePane=enabled
  if(enabled){
    priorCompare=comparePatterns
    priorRightKind=rightKind
    priorThreeLeft={tabId:specTabs.current?.id,raw,leftPattern,leftRtlFollow,
      anchor:leftRtlPreviewOwner?null:leftRtlAnchor}
    specTabs.follow();specTabs.invalidate()
    raw=true;leftPattern=false;leftRtlFollow=false;leftRtlAnchor=null
    leftRtlRanges=[];leftRtlJumpId=null;leftRtlPreviewOwner=null
    if(rightKind!=='rtl')selectRightKind('rtl',false,false)
    comparePatterns=true
  }else{
    comparePatterns=priorCompare
    if(restoreKind&&rightKind==='rtl'&&priorRightKind!=='rtl'){
      artifactTabs.follow();artifactTabs.invalidate()
      rightKind=priorRightKind;assertions=rightKind==='sva';cancelNavigation()
    }
    if(restoreKind&&priorThreeLeft){
      specTabs.activate(priorThreeLeft.tabId);specTabs.invalidate()
      raw=priorThreeLeft.raw;leftPattern=priorThreeLeft.leftPattern
      leftRtlFollow=priorThreeLeft.leftRtlFollow;leftRtlAnchor=priorThreeLeft.anchor
      leftRtlRanges=[];leftRtlJumpId=null;leftRtlPreviewOwner=null
    }
    priorThreeLeft=null
  }
  compareKey=''
  $('workspace').classList.toggle('three-pane',enabled)
  threeButton.setAttribute('aria-pressed',String(enabled))
  splitLayout.setThreePane(enabled)
  stackedView=splitLayout.isStacked()
  preserveSpecScroll=true;preserveRightScroll=true
  if(redraw)render()
}
function updateThreePaneAvailability(){
  const bounds=$('workspace').getBoundingClientRect()
  const available=threePaneAvailable(bounds.width,bounds.height)
  threeButton.disabled=!available
  const layout=resolveLayout(bounds.width)
  threeButton.dataset.layoutStatus=layout.status
  threeButton.title=layout.status==='unknown'?'3ペインの配置は未判定です(幅を測定できません)。4ペインと比率の根拠は仕様上未決のため確定表示しません。':available?'仕様・RTL・検証パタンを横並びで表示します。':
    '仕様・RTL・検証パタンの表示にはワークスペースの幅1126px(各ペイン360px以上)、高さ360px以上。収まらない場合は2ペインで表示しますが必要です。'
  if(!available&&threePane)setThreePane(false,true,true)
  syncMultiPanePanel()
}
threeButton.onclick=()=>setThreePane(!threePane,true,true)
$('split-orientation').addEventListener('click',()=>setThreePane(false),true)
compareToggle.addEventListener('click',event=>{
  if(threePane){event.preventDefault();event.stopImmediatePropagation();setThreePane(false)}
},true)
window.addEventListener('resize',updateThreePaneAvailability)
const threePaneObserver=new ResizeObserver(updateThreePaneAvailability)
threePaneObserver.observe($('workspace'))
updateThreePaneAvailability()
if(linkState.get('rev')===snapshot.snapshotId&&linkState.get('three')==='1'&&rightKind==='rtl'){
  const bounds=$('workspace').getBoundingClientRect()
  if(threePaneAvailable(bounds.width,bounds.height))setThreePane(true,false)
}
if(!current){
  if(snapshot.session){
    const {setupFirstRequirement}=await import('../features/gap-review/manual-requirement.mjs')
    setupFirstRequirement(snapshot,db)
  }else $('notice').textContent='対象プロファイルに要求がありません。'
}else{
if(snapshot.windowed){
  $('status').textContent='関連情報を取得中…'
  try{
    await fetchWindow(current.id)
    if(selectedPattern&&remotePatterns.has(current.id)&&!remotePatterns.get(current.id).ids.includes(selectedPattern)){
      await fetchPatternPage(current.id,{pattern:selectedPattern})
    }
    current=db.get(current.id)||current
  }catch(error){failedWindow();throw error}
}
// A bookmarked selection is an explicit jump even when Follow is off.
// Never reinterpret an anchor from an older snapshot as a current selection.
const initialAnchor=linkState.get('rev')===snapshot.snapshotId?linkState.get('anchor'):null
if(snapshot.lazyAnchors&&initialAnchor&&/^[A-Z][A-Z0-9_-]*$/.test(initialAnchor)&&!db.has(initialAnchor)){
  try{
    const response=await fetch(browse+'anchor/'+initialAnchor)
    if(response.ok)db.set(initialAnchor,await response.json())
  }catch{}
}
const initial=db.get(initialAnchor)
const initialSourceJump=restoreSourceJump(linkState,snapshot.snapshotId,id=>db.get(id))
let initialLinked=initial?.valid&&[...rtl(current),...checks(patterns(current))].some(a=>a.id===initial.id)
if(initial?.valid&&!initialLinked&&implementation(current).remoteId){
  try{
    const response=await fetch(browse+'impact-anchor/'+current.id+'?'+new URLSearchParams({anchorId:initial.id}))
    if(response.ok)initialLinked=await response.json()
  }catch{}
}
scheduleRender(artifactTabs.current||specTabs.current?undefined:initialSourceJump||(initialLinked?initial:undefined))

if(missingRequestedRequirement&&current){
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','要求の復元を確認')
  const title=document.createElement('h2');title.textContent='指定された要求を復元できません'
  const message=document.createElement('p')
  message.textContent=requestedRequirement+' は表示中の版で確認できません。表示する要求を明示的に選択してください。'
  const form=document.createElement('form'), input=document.createElement('input')
  input.required=true;input.placeholder='要求 ID';input.setAttribute('aria-label','要求 ID')
  const submit=document.createElement('button');submit.textContent='指定した要求を開く'
  const fallback=document.createElement('button');fallback.type='button';fallback.textContent=current.id+' を開く'
  const error=document.createElement('p');error.setAttribute('role','status')
  const open=item=>{pendingMissingRequirement=false;dialog.close();dialog.remove();choose(item);bookmark()}
  fallback.onclick=()=>open(current)
  form.onsubmit=async event=>{
    event.preventDefault();const id=input.value.trim().toUpperCase()
    if(!/^[A-Z][A-Z0-9_-]{0,199}$/.test(id)){error.textContent='要求 ID を確認してください。';return}
    submit.disabled=true
    try{
      if(snapshot.windowed&&!known.has(id)&&!db.has(id))await fetchWindow(id)
      const item=known.get(id)||db.get(id)
      if(item?.kind!=='Requirement')throw Error('要求を確認できません。')
      open(item)
    }catch{error.textContent='要求を確認できません。';submit.disabled=false}
  }
  form.append(input,submit,fallback,error);dialog.append(title,message,form)
  dialog.addEventListener('cancel',event=>event.preventDefault())
  document.body.append(dialog);dialog.showModal();input.focus()
}

const compareMatrixRow=async(req,row,checkpoint)=>{
  const target=db.get(req.id)||known.get(req.id)
  if(!target){$('notice').textContent='選択した要求を現在の版で取得できません。';return false}
  if(!row){choose(target);return}
  if(checkpoint&&!row.cps.includes(checkpoint))return false
  if(pinned){
    if(!confirm('RTLペインは '+pinned.id+' に固定中です。固定を解除して検証パタンと比較しますか？'))return false
    selectionContext.paneView('rtl',{pinned:false})
  }
  const selected=checkpoint??row.cps[0]
  rightKind='pattern';raw=true;assertions=false;follow=false;pinned=null
  preserveSpecScroll=false;preserveRightScroll=false
  choose(target)
  const patternId=selected?.pattern.id||null
  if(snapshot.windowed&&patternId){
    relatedNavigation?.abort()
    const controller=relatedNavigation=new AbortController(), intent=navigation
    const active=()=>!controller.signal.aborted&&navigation===intent&&current.id===target.id
    try{
      if(!loaded.has(target.id))await fetchWindow(target.id,controller.signal)
      if(!active())return
      if(remotePatterns.has(target.id)&&!remotePatterns.get(target.id).ids.includes(patternId)&&
         !await fetchPatternPage(target.id,{pattern:patternId},controller.signal))return
      if(!active())return
    }catch(error){if(active()&&error.name!=='AbortError')$('notice').textContent=error.message;return}
    finally{if(relatedNavigation===controller)relatedNavigation=null}
  }
  selectedPattern=patternId
  selectedCheckpoint=selected?.cp.id||null
  matrixGap=row.cps.length?null:(row.ob?'義務 '+row.ob.id+' に対応するcheckpointがありません。':'受入条件 '+row.ac.id+' の検証義務が登録されていません。')
  scheduleRender()
}
const featureError=error=>{$('notice').textContent='機能を読み込めませんでした。再試行できます。';console.error(error)}
function evidenceFeature(label,initialize,id){
  const button=document.createElement('button')
  button.textContent=label
  if(id)button.id=id
  $('evidence-commands').append(button)
  const ensure=createLazyFeature(()=>initialize(button))
  bindLazyButton(button,ensure,featureError)
  return ensure
}
evidenceFeature('検証表',async button=>{
  const {setupMatrix}=await import('../features/trace-graph/matrix.js')
  setupMatrix(worker,compareMatrixRow,snapshot.profileId,snapshot.snapshotId,button,
    files.filter(f=>f.artifactKind==='coverage').map(f=>f.id))
},'matrix-open')

const sourceSearchFile=id=>{
  if(id==='spec'&&!raw&&!specTabs.current||id==='verification'&&
      rightSearchPane(rightKind)!=='verification')return null
  const view=mounted.get(id)
  if(id==='verification'&&rightKind==='log'&&view?.file?.artifactKind!=='log')return null
  if(id==='rtl'&&(rightSearchPane(rightKind)!=='rtl'||
      !(rightKind==='rtl'?['rtl']:rightKind==='spec'?['spec']:['test','uvm']).includes(view?.file?.artifactKind)))return null
  return view&&$(id)?.contains(view.node)?view.file:null
}
const sourceSearch=createLazySourceSearch(sourceSearchFile,searchArtifacts.list,worker,searchArtifacts.get)
sourceSearch.setSession(snapshot.session,snapshot.snapshotId)
for(const [side,label] of [['spec','表示中の仕様原文を検索'],['right','表示中の比較原文を検索']]){
  const pane=()=>side==='spec'?'spec':rightSearchPane(rightKind)
  paneCommands.register({id:'search.source.'+side,label,scope:side,palette:true,target:side,ariaLabel:label,
    disabledReason:'検索できる原文を表示してください。',enabledPredicate:()=>!!pane()&&!!sourceSearchFile(pane()),
    execute:()=>sourceSearch.open(pane())})
}
  paneCommands.register({id:'search.source',label:'プロジェクト全体の原文を検索',scope:'project',
    ariaLabel:'プロジェクト全体の原文を検索',palette:true,target:'project',
    enabledPredicate:()=>true,execute:()=>sourceSearch.openGlobal()})
  for(const [side,label] of [['spec','仕様原文の検索'],['right','比較原文の検索']]){
    const id='search.source.'+side,field=document.createElement('label'),select=document.createElement('select')
    field.append(label+' ')
    select.add(new Option('無効',''))
    for(const binding of ['Ctrl+Alt+J','Ctrl+Alt+K'])select.add(new Option(binding,binding))
    select.value=paneCommands.binding(id)||''
    select.onchange=()=>{
      const result=paneCommands.setBinding(id,select.value||null)
      if(!result.ok){select.value=paneCommands.binding(id)||''
        $('notice').textContent='移動キーを設定できませんでした。重複または保存設定を確認してください。'}
    }
    field.append(select);shortcutSettings.append(field)
  }
  const specTraceButton=$('spec-trace-open')
  const updateSpecTrace=()=>{specTraceButton.hidden=$('right-kind').value!=='rtl'}
  $('right-kind').addEventListener('change',updateSpecTrace)
  updateSpecTrace()
  specTraceButton.onclick=()=>{
    if(current?.kind==='Requirement')sourceSearch.openTrace(current.id)
    else $('status').textContent='要求を選択してください。'
  }
  evidenceFeature('Timing Chart',async button=>{
  const {setupTimingChart}=await import('../features/waveform/timing-view.js')
  setupTimingChart({files,session:snapshot.session,searchRtl:term=>sourceSearch.open('rtl',term),
    jumpToRtl:(file,span)=>window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{
      artifact:file.id,hash:file.hash,span,search:true}})),
    requirementContext:()=>current?.kind==='Requirement'?{id:current.id,title:current.title,anchor:spec(current)[0]||null}:null,
    jumpToSource:(anchor,id)=>window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{
      artifact:anchor.artifact,span:anchor.snapshot.span,search:true,relatedIds:[id]}}))},button)
  },'timing-chart-open')
  ensureWaveform=evidenceFeature('波形 VCD',async button=>{
  const {setupWaveform}=await import('../features/waveform/waveform.js')
  return setupWaveform(files,snapshot,{requirement:()=>current?.id,searchRtl:term=>sourceSearch.open('rtl',term),
    requirementContext:()=>current?.kind==='Requirement'?{id:current.id,title:current.title,
      statement:current.statement,anchor:spec(current)[0]||null}:null},button)
  },'waveform-open')
  evidenceFeature('EDA 制約',async button=>{
    const {setupEda}=await import('../features/waveform/eda.js')
    setupEda(snapshot,()=>current?.id,files,button)
  })
  evidenceFeature('UVM 構造',async button=>{
    const {setupUvm}=await import('../features/waveform/uvm.js')
    setupUvm(files,snapshot,button)
  },'uvm-structure-open')
  bindLazyButton($('sva-structure'),async()=>{
    const {setupSva}=await import('../features/waveform/sva.js')
    setupSva(files,snapshot,()=>{
      const pane=mounted.get('verification')
      if(!pane)return null
      const anchor=pane.active?.find(a=>a.artifact===pane.art&&a.snapshot?.span)
      const position=visibleSourcePosition($('verification'),pane.first)
      return {art:pane.art,line:pane.primary?.snapshot?.span?.startLine??
        anchor?.snapshot?.span?.startLine??position?.line??pane.first}
    })
  },featureError)
  setupAntecedentCoverage(files,snapshot)
  const ensureDiagram=evidenceFeature('回路図',async button=>{
  const {setupDiagram}=await import('../features/spec-rtl/diagram.js')
  return setupDiagram(files,snapshot,{requirement:()=>current?.id,
    openWaveSignal:args=>ensureWaveform().then(view=>view.openSignal(args)),chooseRequirement:async id=>{
    try{
      if(snapshot.windowed&&!loaded.has(id))await fetchWindow(id)
      const record=db.get(id)||known.get(id)
      if(record?.kind==='Requirement')choose(record)
    }catch(error){$('status').textContent=error.message}
  }},button)
  },'diagram-open')
for(const event of ['pointerover','focusin'])$('links').addEventListener(event,e=>{
  const button=e.target.closest('button[data-id]')
  if(!button||!$('links').contains(button))return
  const target=relatedTarget(linksImpact,button.dataset.id)
  if(target)warmRelatedRtl(target.anchor)
})
setupDiagramPreviews(fetch,()=>snapshot)
document.addEventListener('click',event=>{
  if(event.target.closest('[data-diagram-preview]')){event.stopPropagation();return}
  const block=event.target.closest('[data-math-block]')
  if(block){
    event.stopPropagation()
    const view=mounted.get('spec'), line=Number(block.dataset.mathBlock)
    if(view?.art!==block.dataset.mathArt)return
    const query=new URLSearchParams({artifact:view.art,hash:view.hash,first:String(line),count:'66'})
    fetch('/api/v1/source-preview?'+query,{headers:{'X-SAEL-Session':snapshot.session||''}})
      .then(response=>{if(!response.ok)throw Error('数式原文を取得できません。');return response.json()})
      .then(data=>{if(block.isConnected)openMathPreview(extractMathBlock(data.rows,data.truncated,line))})
      .catch(error=>{$('notice').textContent=error.message})
    return
  }
  const math=event.target.closest('[data-math-source]')
  if(math){event.stopPropagation();openMathPreview(math.dataset.mathSource);return}
  const artifact=event.target.closest('[data-artifact-open]')
  if(artifact){
    event.stopPropagation()
    const file=db.get(artifact.dataset.artifactOpen)||known.get(artifact.dataset.artifactOpen)
    if(file?.kind==='Artifact')(file.artifactKind==='spec'?specTabs:artifactTabs).openFile(file.id)
    return
  }
  const button=event.target.closest('[data-diagram-open]')
  if(!button)return
  event.stopPropagation()
  ensureDiagram().then(open=>open(button.dataset.diagramOpen)).catch(featureError)
},true)

if(snapshot.session){
  let indexJobId=null,indexState='idle',connectionMode='online'
  const warning=$('connection-warning'), connectionRetry=$('connection-retry')
  function connectionState(mode){
    connectionMode=mode
    setWritable(mode==='online')
    warning.hidden=mode==='online'
    warning.querySelector('span').textContent=mode==='restarted'?
      'Coreが再起動しました。保存するには画面を再読込してください。':
      mode==='offline'?
      'Coreとの接続が切れました。表示中の版を保持し、保存を停止しています。':
      mode==='problem'?'Coreの更新に問題があります。保存を停止しています。':
      mode==='stale'?'新版があります。保存するには新版を開いてください。':''
    connectionRetry.textContent=mode==='restarted'?'再読込':mode==='stale'?'新版を開く':'接続を確認'
  }
  connectionRetry.onclick=()=>['stale','restarted'].includes(connectionMode)?location.reload():pollStatus()
  $('fresh').onclick=async()=>{
    if(connectionMode==='offline')return pollStatus()
    if(indexState==='cancelling')return
    if(indexJobId&&indexState==='running'){
      try{
        const response=await fetch('/api/v1/index/cancel',{method:'POST',headers:{
          'Content-Type':'application/json','X-SAEL-Session':snapshot.session,'X-SAEL-Confirm':'yes'},
          body:JSON.stringify({jobId:indexJobId})})
        const result=await response.json()
        if(!response.ok)throw Error(result.message||'索引をキャンセルできません。')
        indexState='cancelling';$('fresh').textContent='索引を停止しています…'
      }catch(error){$('notice').textContent=error.message||'索引をキャンセルできません。'}
      return
    }
    location.reload()
  }
  let activeStatus=null,statusEpoch=0
  function markOffline(){
    statusEpoch++
    activeStatus?.abort();activeStatus=null
    connectionState('offline')
    $('fresh').hidden=false;$('fresh').textContent='再接続'
  }
  async function pollStatus(){
    if(document.hidden||activeStatus)return
    if(!navigator.onLine){markOffline();return}
    const epoch=statusEpoch,controller=new AbortController()
    activeStatus=controller
    const timeout=setTimeout(()=>controller.abort(),10000)
    try{
      const response=await fetch('/api/v1/status',{cache:'no-store',signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('status')
      const status=await response.json()
      if(epoch!==statusEpoch)return
      const changed=status.snapshotId!==snapshot.snapshotId
      connectionState(statusMode(snapshot,status))
      indexJobId=status.indexJobId;indexState=status.indexState||'idle'
      $('index-state').hidden=!status.indexing
      $('index-state').textContent=status.indexing?'索引更新中 · 表示中は旧snapshotです':''
      $('fresh').hidden=!changed&&!status.problem&&!status.indexing&&indexState!=='canceled'
      $('fresh').textContent=status.indexing?(indexState==='cancelling'?'索引を停止しています…':
        '索引をキャンセル'+(status.indexProgress?' · '+indexProgressText(status.indexProgress):'')):
        indexState==='canceled'?'索引を再試行（現行版を保持）':status.problem?'更新失敗・再読込':changed?'新版を開く':'索引更新中'
    }catch{
      if(epoch!==statusEpoch||document.querySelector('.permission-revoked'))return
      connectionState('offline')
      $('fresh').hidden=false;$('fresh').textContent='再接続'
    }
    finally{clearTimeout(timeout);if(activeStatus===controller)activeStatus=null}
  }
  window.addEventListener('offline',markOffline)
  window.addEventListener('online',()=>{markOffline();void pollStatus()})
  setInterval(pollStatus,6000)
  pollStatus()
  let selection=null
  let reviewController=null
  async function ensureReview(){
    if(!reviewController){
      const {setupReview}=await import('../features/gap-review/review.js')
      reviewController=setupReview(snapshot,()=>current,db,()=>{
        const saved=selection||capture()
        selection=null
        return saved
      },async (id,signal)=>{
        const target=known.get(id)||db.get(id)
        if(target?.kind!=='Requirement'||target.id===current.id)return
        const token=navigation
        if(snapshot.windowed&&!loaded.has(id))await fetchWindow(id,signal)
        if(!signal.aborted&&token===navigation)choose(target)
      },()=>captureForAction())
    }
    return reviewController
  }
  // A confirmed save-and-next action resumes only on the exact published snapshot.
  try{
    const raw=sessionStorage.getItem('sael:review-next:v1')
    if(raw){
      sessionStorage.removeItem('sael:review-next:v1')
      const handoff=JSON.parse(raw)
      if(handoff.projectId===snapshot.projectId&&handoff.profileId===snapshot.profileId&&
          handoff.snapshotId===snapshot.snapshotId&&/^[A-Za-z][A-Za-z0-9_.:-]{0,159}$/.test(handoff.id||'')&&
          /^[A-Za-z][A-Za-z0-9_.:-]{0,159}$/.test(handoff.sourceId||'')){
        const intent=navigation
        ;(async()=>{
          try{
            if(['Requirement','VerificationObligation','Waiver'].includes(handoff.kind)){
              const controller=await ensureReview()
              if(navigation===intent&&!accessRevoked)controller.showTrace(handoff.id,handoff.kind)
              return
            }
            let source=known.get(handoff.sourceId)||db.get(handoff.sourceId)
            if(!source&&snapshot.windowed){
              const response=await fetch('/api/browse/'+snapshot.snapshotId+'/pattern/'+encodeURIComponent(handoff.sourceId))
              if(response.ok)source=await response.json()
              else await fetchWindow(handoff.sourceId)
              source=source||known.get(handoff.sourceId)||db.get(handoff.sourceId)
            }
            const requirementId=source?.kind==='Requirement'?source.id:source?.requirements?.[0]
            if(requirementId&&snapshot.windowed&&!known.has(requirementId))await fetchWindow(requirementId)
            const item=known.get(requirementId)||db.get(requirementId)
            if(navigation!==intent||accessRevoked||item?.kind!=='Requirement'){
              $('notice').textContent='保存済みです。次の対象の要求を一覧から選択してください。'
              return
            }
            const controller=await ensureReview()
            if(navigation!==intent||accessRevoked)return
            choose(item);controller.showTrace(handoff.id)
          }catch{$('notice').textContent='保存済みです。次のレビュー対象を一覧から選択してください。'}
        })()
      }
    }
  }catch{}
  document.addEventListener('sael:review-trace',async event=>{
    try{(await ensureReview()).showTrace(event.detail)}
    catch(error){$('notice').textContent=error.message}
  })
  function capture(){
    const sel=window.getSelection()
    if(sel.isCollapsed||!sel.rangeCount)return null
    const range=sel.getRangeAt(0)
    const left=sourceSelectionPoint(range.startContainer,range.startOffset)
    const right=sourceSelectionPoint(range.endContainer,range.endOffset,'end')
    if(!left||!right||left.row.parentElement!==right.row.parentElement)return null
    const start=left.line+':'+left.column,end=right.line+':'+right.column
    if(start===end)return null
    const pane=left.row.parentElement.id, art=mounted.get(pane)?.art
    if(!art)return null
    if(pane==='spec'&&db.get(art)?.artifactKind==='spec'){
      const contains=(span)=>
        (Number(left.line)>span.startLine||Number(left.line)===span.startLine&&left.column>=span.startColumn)&&
        (Number(right.line)<span.endLine||Number(right.line)===span.endLine&&right.column<=span.endColumn)
      const linked=current.deferredSourceCount?null:(current.sourceAnchors||[]).some(id=>{
        const anchor=db.get(id)
        return anchor?.valid&&anchor.artifact===art&&contains(anchor.snapshot.span)
      })
      return {art,pane,range:start+'-'+end,kind:'spec',linked,first:Number(left.line),column:left.column,
        last:Number(right.line),endColumn:right.column}
    }
    const kind=db.get(art)?.artifactKind||'rtl'
    return {art,pane,range:start+'-'+end,kind,first:Number(left.line),column:left.column,
      last:Number(right.line),endColumn:right.column}
  }
  let keyboardSourceSelection=null
  // A drag can span several source rows. Resolve the whole half-open range
  // without replacing the browser's text selection or changing review state.
  document.addEventListener('pointerup',event=>{
    if(event.button!==0||!event.target.closest?.('#spec,#rtl'))return
    const range=capture()
    if(!range||!['spec','rtl'].includes(range.pane)||
      !$(range.pane).contains(event.target)||
      range.first>range.last||range.first===range.last&&range.column>=range.endColumn)return
    hitFromSearch=false
    hitArtifact=range.art;hitLine=range.first
    hitRange={column:range.column,lastLine:range.last,endColumn:range.endColumn}
    hitAnchorPage=null
    hitAnchors=snapshot.windowed?[]:[...anchorsInSelection(spans.get(range.art),
      range.first,range.column,range.last,range.endColumn)].map(anchor=>anchor.id)
    hitAnchorTotal=hitAnchors.length
    hitAnchorOffset=0;hitOwnerOffset=0;hitLocalOwners=null
    showHitPage(false)
  },true)
  function captureForAction(){
    const live=capture()
    if(live)return live
    const saved=keyboardSourceSelection, view=saved&&mounted.get(saved.range.pane)
    if(saved&&saved.navigation===navigation&&view?.art===saved.range.art&&view.hash===saved.hash)return saved.range
    // A rendered Markdown table cell is selected without a DOM text range.
    // Preserve its source coordinates for the same draft actions as text.
    const specView=mounted.get('spec')
    if(cellNode?.isConnected&&selectedCell?.art===specView?.art&&selectedCell?.hash===specView?.hash){
      const cell=selectedCell
      const linked=current.deferredSourceCount?null:(current.sourceAnchors||[]).some(id=>{
        const anchor=db.get(id), span=anchor?.snapshot?.span
        return anchor?.valid&&anchor.artifact===cell.art&&span&&
          (cell.first>span.startLine||cell.first===span.startLine&&cell.column>=span.startColumn)&&
          (cell.last<span.endLine||cell.last===span.endLine&&cell.endColumn<=span.endColumn)
      })
      return {...cell,linked}
    }
    return null
  }
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape'){keyboardSourceSelection=null;return}
    if(event.key!=='Tab')return
    const range=capture()
    if(range)keyboardSourceSelection={range,navigation,hash:mounted.get(range.pane)?.hash}
  },true)
  document.addEventListener('pointerdown',event=>{
    if(!event.target.closest('[data-source-selection-action]'))keyboardSourceSelection=null
    if(!event.target.closest('[data-source-selection-action], [data-cell-start], .command-menu > summary')){
      cellNode?.classList.remove('cell-selected');cellNode=null;selectedCell=null
    }
  },true)
  // Explicit action keeps ordinary text selection and review drafts unchanged.
  const selectionLink=document.createElement('button')
  selectionLink.dataset.sourceSelectionAction=''
  selectionLink.textContent='選択範囲の関連'
  selectionLink.title='RTL・SVA・テストコードの選択範囲から関連アンカーを確認'
  $('right-kind').after(selectionLink)
  const selectionDialog=document.createElement('dialog')
  selectionDialog.setAttribute('aria-label','選択範囲の関連')
  document.body.append(selectionDialog)
  let selectionRequest=null
  const actionSelections=createSourceActionSelection()
  selectionLink.onpointerdown=()=>actionSelections.remember(selectionLink,captureForAction())
  const specSelection=document.createElement('button')
  specSelection.id='spec-selection'
  specSelection.dataset.sourceSelectionAction=''
  specSelection.hidden=$('source-format').hidden
  specSelection.textContent='仕様範囲の関連'
  specSelection.title='仕様本文または表セルを選択して関連を確認'
  $('source-format').after(specSelection)
  let selectedCell=null,cellNode=null
  function selectSpecCell(event){
    const cell=event.target.closest('[data-cell-start]')
    if(!cell||event.target.closest('button,a')||!$('spec').contains(cell)||!window.getSelection().isCollapsed)return
    const row=cell.closest('[data-source-line]'), view=mounted.get('spec')
    if(!row||!view)return
    const line=Number(row.dataset.sourceLine), column=Number(cell.dataset.cellStart)+1
    const endColumn=Number(cell.dataset.cellEnd)+1
    if(!Number.isSafeInteger(line)||column>=endColumn)return
    event.preventDefault();event.stopPropagation()
    cellNode?.classList.remove('cell-selected')
    cellNode=cell;cell.classList.add('cell-selected')
    selectedCell={kind:'spec',pane:'spec',art:view.art,hash:view.hash,first:line,column,last:line,endColumn,
      range:line+':'+column+'-'+line+':'+endColumn}
    // A cell can contain several anchors. Query its exact source interval
    // while retaining the cell selection for the explicit review tools.
    hitFromSearch=false
    hitLine=line
    hitArtifact=view.art
    hitRange={column,endColumn}
    hitAnchorPage=null
    hitAnchors=snapshot.windowed?[]:columnHighlights(spans.get(view.art),line,column,endColumn).map(a=>a.id)
    hitAnchorTotal=hitAnchors.length
    hitAnchorOffset=0;hitOwnerOffset=0;hitLocalOwners=null
    showHitPage()
  }
  $('spec').addEventListener('click',selectSpecCell,true)
  $('spec').addEventListener('keydown',event=>{
    if(event.key==='Enter'||event.key===' ')selectSpecCell(event)
  },true)
  specSelection.onpointerdown=()=>actionSelections.remember(specSelection,captureForAction())
  specSelection.onclick=()=>{
    const range=actionSelections.take(specSelection,captureForAction)||
      (cellNode?.isConnected&&selectedCell?.art===mounted.get('spec')?.art&&
        selectedCell?.hash===mounted.get('spec')?.hash?selectedCell:null)
    if(range?.pane!=='spec'||!['spec','rtl'].includes(range.kind)){
      $('notice').textContent='左ペインの原文または表セルを選択してください。';return
    }
    selectionDialog.showModal()
    showSelectionPage(range)
  }
  selectionDialog.addEventListener('close',()=>{selectionRequest?.abort();actionSelections.clear()})
  const selectionLabels={exact:'完全一致',contains:'選択を包含',contained:'選択に包含',overlap:'部分重複'}
  function selectionElement(parent,tag,text){
    const node=document.createElement(tag)
    if(text!==undefined)node.textContent=text
    parent.append(node)
    return node
  }
  function chooseSelectionTarget(target,range){
    const keep=selectionPaneToPreserve(range,mounted.get(range.pane))
    selectionDialog.close()
    if(keep==='spec')preserveSpecScroll=true
    if(keep==='rtl')preserveRTLScroll=true
    if(keep==='verification')preserveRightScroll=true
    choose(target)
    if(keep)setMobilePane(keep==='spec'?'spec':'right')
  }
  async function showSelectionPage(range,start=0){
    selectionRequest?.abort()
    const controller=new AbortController()
    selectionRequest=controller
    selectionDialog.replaceChildren()
    const header=selectionElement(selectionDialog,'header')
    selectionElement(header,'strong','選択範囲の関連 · '+range.range)
    selectionElement(header,'button','閉じる').onclick=()=>selectionDialog.close()
    const body=selectionElement(selectionDialog,'div','関連範囲を取得中…')
    try{
      let page
      if(snapshot.windowed){
        const query=new URLSearchParams({artifact:range.art,first:range.first,column:range.column,
          last:range.last,endColumn:range.endColumn,start,size:20})
        page=await fetchSelectionResult('selection-page',query,controller.signal,status=>{
          body.textContent=status===429?'他の範囲索引を準備中です…':'範囲索引を準備中です…'
        })
      }else{
        const cmp=(a,b)=>a[0]-b[0]||a[1]-b[1]
        const begin=[range.first,range.column], end=[range.last,range.endColumn]
        const selected=selectionAnchorPage(spans.get(range.art),range.first,range.column,range.last,range.endColumn,start,20)
        const items=[]
        for(const anchor of selected.items){
          const s=anchor.snapshot.span,a=[s.startLine,s.startColumn],b=[s.endLine,s.endColumn]
          const match=cmp(a,begin)===0&&cmp(b,end)===0?'exact':cmp(a,begin)<=0&&cmp(b,end)>=0?'contains':
            cmp(begin,a)<=0&&cmp(end,b)>=0?'contained':'overlap'
          items.push({id:anchor.id,start:a,end:b,match})
        }
        page={items,total:selected.total}
      }
      if(controller.signal.aborted)return
      body.replaceChildren()
      selectionElement(body,'p',`${page.total} 範囲 · ${page.total?start+1:0}–${Math.min(start+20,page.total)}`)
      const allOwners=selectionElement(body,'details')
      selectionElement(allOwners,'summary','選択範囲全体の関連要求')
      const ownerBody=selectionElement(allOwners,'div')
      let ownerTicket=0
      const localOwners=()=>{
        function* ids(){
          for(const anchor of anchorsInSelection(spans.get(range.art),range.first,range.column,range.last,range.endColumn))
            yield anchor.id
        }
        return reverse(ids()).map(owner=>owner.id).sort()
      }
      let localIds=null
      async function showAllOwners(offset=0){
        const ticket=++ownerTicket
        ownerBody.textContent='関連要求を取得中…'
        try{
          let result
          if(snapshot.windowed){
            const query=new URLSearchParams({artifact:range.art,first:range.first,column:range.column,
              last:range.last,endColumn:range.endColumn,start:offset,size:20})
            result=await fetchSelectionResult('reverse-selection',query,controller.signal)
          }else{
            localIds??=localOwners()
            result={items:localIds.slice(offset,offset+20),total:localIds.length}
          }
          if(controller.signal.aborted||ticket!==ownerTicket)return
          ownerBody.replaceChildren()
          selectionElement(ownerBody,'small',result.total+' 件')
          for(const id of result.items){
            const link=selectionElement(ownerBody,'button',id)
            const details=selectionElement(ownerBody,'button','根拠')
            details.setAttribute('aria-label',id+' の関連根拠')
            details.onclick=()=>openReverseDetails(id,{artifact:range.art,first:range.first,column:range.column,
              last:range.last,endColumn:range.endColumn},()=>selectionDialog.close())
            link.onclick=async()=>{
              try{
                if(snapshot.windowed&&!loaded.has(id))await fetchWindow(id,controller.signal)
                if(controller.signal.aborted)return
                const target=known.get(id)||db.get(id)
                if(target)chooseSelectionTarget(target,range)
              }catch(error){if(!controller.signal.aborted)ownerBody.textContent=error.message}
            }
          }
          if(offset>0)selectionElement(ownerBody,'button','要求 前へ').onclick=()=>showAllOwners(Math.max(0,offset-20))
          if(offset+20<result.total)selectionElement(ownerBody,'button','要求 次へ').onclick=()=>showAllOwners(offset+20)
        }catch(error){if(!controller.signal.aborted&&ticket===ownerTicket)ownerBody.textContent=error.message}
      }
      allOwners.ontoggle=()=>{if(allOwners.open&&!ownerTicket)showAllOwners()}
      for(const item of page.items){
        const row=selectionElement(body,'p',`${selectionLabels[item.match]} · ${item.id} · ${item.start.join(':')}–${item.end.join(':')} `)
        const owners=selectionElement(row,'button','関連要求')
        let list=null
        const ownerLookup=createSelectionLookup()
        const showOwners=async(start=0)=>{
          const ticket=ownerLookup.begin()
          const signal=AbortSignal.any([controller.signal,ticket])
          owners.disabled=true
          try{
            const ids=snapshot.windowed?(await (async()=>{
              const response=await fetch(browse+'reverse-batch?'+new URLSearchParams({ids:item.id,start,size:20}),{signal})
              if(!response.ok)throw Error('関連要求を取得できません。')
              return await response.json()
            })()):(()=>{const all=reverse([item.id]).map(r=>r.id);return {items:all.slice(start,start+20),total:all.length}})()
            if(signal.aborted||!ownerLookup.isCurrent(ticket))return
            if(!list)list=selectionElement(row,'span')
            list.replaceChildren()
            for(const id of ids.items){
              const link=selectionElement(list,'button',id)
              link.onclick=async()=>{
                try{
                  if(snapshot.windowed&&!loaded.has(id))await fetchWindow(id,signal)
                  if(signal.aborted||!ownerLookup.isCurrent(ticket))return
                  const target=known.get(id)||db.get(id)
                  if(target)chooseSelectionTarget(target,range)
                }catch(error){if(!signal.aborted&&ownerLookup.isCurrent(ticket))$('notice').textContent=error.message}
              }
            }
            if(!ids.items.length)selectionElement(list,'small','関連要求なし')
            if(start>0)selectionElement(list,'button','要求 前へ').onclick=()=>showOwners(Math.max(0,start-20))
            if(start+20<ids.total)selectionElement(list,'button','要求 次へ').onclick=()=>showOwners(start+20)
          }catch(error){if(!signal.aborted&&ownerLookup.isCurrent(ticket))selectionElement(row,'small',error.message)}
          finally{if(ownerLookup.isCurrent(ticket))owners.disabled=false}
        }
        owners.onclick=()=>showOwners()
      }
      if(start>0)selectionElement(body,'button','前へ').onclick=()=>showSelectionPage(range,Math.max(0,start-20))
      if(start+20<page.total)selectionElement(body,'button','次へ').onclick=()=>showSelectionPage(range,start+20)
    }catch(error){if(!controller.signal.aborted)body.textContent=error.message}
  }
  selectionLink.onclick=()=>{
    const range=actionSelections.take(selectionLink,captureForAction)
    selectionDialog.showModal()
    if(range&&range.pane!=='spec'){showSelectionPage(range);return}
    const view=mounted.get('rtl')
    if(!view){selectionDialog.close();$('notice').textContent='RTL本文を表示してください。';return}
    selectionDialog.replaceChildren()
    selectionElement(selectionDialog,'strong','RTL範囲を指定')
    const form=selectionElement(selectionDialog,'form')
    const fields={}
    const line=lastJump?.artifact===view.art?lastJump.snapshot?.span?.startLine||view.first:view.first
    for(const [key,label,value] of [['first','開始行',line],['column','開始列',1],['last','終了行',line],['endColumn','終了列（含まない）',2]]){
      const wrapper=selectionElement(form,'label',label+' '), input=selectionElement(wrapper,'input')
      input.type='number';input.min='1';input.required=true;input.value=String(value);fields[key]=input
    }
    const submit=selectionElement(form,'button','関連を表示');submit.type='submit'
    selectionElement(form,'button','閉じる').onclick=e=>{e.preventDefault();selectionDialog.close()}
    form.onsubmit=e=>{
      e.preventDefault()
      const values=Object.fromEntries(Object.entries(fields).map(([key,input])=>[key,Number(input.value)]))
      const {first,column,last,endColumn}=values
      if(first>last||first===last&&column>=endColumn){$('notice').textContent='終了位置は開始位置より後に指定してください。';return}
      showSelectionPage({...values,pane:'rtl',art:view.art,range:first+':'+column+'–'+last+':'+endColumn})
    }
  }
  const open=$('review-open')
  const manual=$('manual-requirement')
  manual.dataset.sourceSelectionAction=''
  manual.hidden=false
  manual.onpointerdown=()=>actionSelections.remember(manual,captureForAction())
  manual.onclick=async()=>{
    const selection=actionSelections.take(manual,captureForAction)
    if(selection?.kind!=='spec'){
      $('notice').textContent='仕様本文の範囲を選択してください。'
      return
    }
    manual.disabled=true
    try{
      const {openManualRequirement}=await import('../features/gap-review/manual-requirement.mjs')
      await openManualRequirement(snapshot,db.get(selection.art),selection.range,db)
      $('notice').textContent=''
    }catch(error){$('notice').textContent=error.message}
    finally{manual.disabled=false}
  }
  open.dataset.sourceSelectionAction=''
  open.onpointerdown=()=>{selection=captureForAction()}
  open.onclick=async()=>{
    selection=selection||captureForAction()
    open.disabled=true
    try{
      await ensureReview()
    }finally{open.disabled=false}
    open.click()
  }
  // A pointer press can be canceled or released outside the button. Do not
  // reuse that selection on a later keyboard activation or another action.
  // Capture phase runs before each button's own pointerdown handler.
  function clearActionSelections(){
    selection=null
    actionSelections.clear()
  }
  document.addEventListener('pointerdown',clearActionSelections,true)
  document.addEventListener('pointercancel',clearActionSelections,true)
  document.addEventListener('keydown',event=>{
    if(event.key==='Enter'||event.key===' ')clearActionSelections()
  },true)
  const {setupTaskRunner}=await import('../features/change-review/task.js')
  setupTaskRunner(snapshot,()=>current,async candidate=>{
    const review=await ensureReview()
    await review.showCandidate(candidate)
  })
}
}

workNav=setupWorkNavigator(worker,snapshot.projectId,snapshot.profileId,()=>current,openCatalogItem)
if(restoredNavigatorWidth!==null)workNav.restoreWidth(restoredNavigatorWidth)
if(restoredNavigatorOpen!==null)workNav.restoreOpen(restoredNavigatorOpen)
let specEditorViewer=null
let sessionSpecDrafts=null
window.addEventListener('sael:permission-revoked',()=>{
  sessionSpecDrafts?.clear()
  // A restored tab may contain drafts even before an editor has been opened.
  try{
    const keys=[]
    for(let i=0;i<sessionStorage.length;i++){
      const key=sessionStorage.key(i)
      if(key?.startsWith('sael:spec-editor-drafts:v1:'))keys.push(key)
    }
    for(const key of keys)sessionStorage.removeItem(key)
  }catch{}
})
const specDraftScope=artifactId=>({projectId:snapshot.projectId,profileId:snapshot.profileId,
  snapshotId:snapshot.snapshotId,instanceId:snapshot.instanceId??null,artifactId})
function getSessionSpecDrafts(createStore){
  if(!sessionSpecDrafts){
    let storage
    try{storage=sessionStorage}catch{storage={setItem(){throw Error('保存領域を利用できません')}}}
    sessionSpecDrafts=createStore({storage,scope:specDraftScope(null)})
  }
  return sessionSpecDrafts
}
window.addEventListener('sael:open-spec-editor',async event=>{
  if(accessRevoked)return
  const {createSpecEditor,mountSpecEditor,createSessionSpecDrafts,restoreSpecDraft,createDraftAutosave}=await import('../features/spec-rtl/spec-editor.mjs')
  const {encodeSpecDraft}=await import('../features/spec-rtl/spec-editor-setup.mjs')
  if(accessRevoked)return
  const existing=document.getElementById('spec-editor-dialog')
  if(existing){
    // Resolve the current editor before replacing its pending text or draft.
    existing.dispatchEvent(new CustomEvent('sael:request-editor-close',{detail:event.detail}))
    return
  }
  getSessionSpecDrafts(createSessionSpecDrafts)
  const detail=event.detail||{}
  const modal=document.createElement('dialog');modal.id='spec-editor-dialog';modal.className='decision-preview'
  modal.style.cssText='width:min(1400px,96vw);max-width:96vw;max-height:92vh;overflow:auto'
  const close=document.createElement('button');close.textContent='閉じる'
  const choices=document.createElement('div');choices.hidden=true
  const host=document.createElement('section');host.id='spec-editor-viewer'
  modal.append(close,choices,host);document.body.append(modal)
  const editor=createSpecEditor({draftId:detail.draftId,artifactId:detail.artifactId,baseSnapshotId:snapshot.snapshotId,baseDigest:detail.baseDigest})
  const lifetime=new AbortController()
  const externalChange=document.createElement('p')
  externalChange.setAttribute('role','status');externalChange.hidden=true
  modal.insertBefore(externalChange,host)
  window.addEventListener('storage',e=>{
    if(e.key!==changeNoticeKey||!validChangeNotice(e.newValue))return
    // Another tab confirmed a write. Keep the local draft and selection intact.
    externalChange.hidden=false
    externalChange.textContent='別タブで変更が記録されました。編集中の内容はそのままです。最新版を確認する前に Draft を保存してください。'
  },{signal:lifetime.signal})
  let revealSpecAnchor
  if(detail.edit)editor.startEdit()
  specEditorViewer=mountSpecEditor(document,host,{editor,elements:detail.elements||[],snapshotId:snapshot.snapshotId,rightKind:detail.rightKind||'rtl',rightText:detail.rightText,impact:detail.impact,currentDigest:detail.currentDigest,baseText:detail.baseText,currentText:detail.currentText,sourceText:detail.sourceText,sourceBaseOffset:detail.window?.byteOffset??0,views:detail.views,check:detail.check?Object.assign(draft=>detail.check(draft,{signal:lifetime.signal}),{profileId:detail.check.profileId}):undefined,prepareRebase:detail.check?.prepareRebase?saved=>detail.check.prepareRebase(saved,lifetime.signal):undefined,onRevealAnchor:detail.loadWindow?id=>revealSpecAnchor?.(id):undefined,newOp:detail.newOp,onSelect:s=>{detail.onSelect?.(s);publishSelectionContext(selectionContext.pane('spec','SourceOccurrence',s.id))}})
  if(detail.window&&detail.loadWindow){
    const nav=document.createElement('div'),status=document.createElement('span')
    const prev=document.createElement('button'),next=document.createElement('button')
    const deferred=document.createElement('select'),open=document.createElement('button')
    const jumpInput=document.createElement('input'),jump=document.createElement('button')
    prev.textContent='前の範囲';next.textContent='次の範囲';open.textContent='アンカー全体を開く'
    deferred.setAttribute('aria-label','範囲をまたぐアンカー');status.setAttribute('role','status')
    jumpInput.placeholder='行番号 / アンカーID';jumpInput.setAttribute('aria-label','移動先の行番号またはアンカーID')
    jump.textContent='移動'
    nav.append(prev,next,jumpInput,jump,deferred,open,status);modal.insertBefore(nav,host)
    let current={...detail.window,anchorOffset:0,focus:null},history=[],busy=false
    const refresh=()=>{
      prev.disabled=busy||(!history.length&&current.previousLine==null)
      next.disabled=busy||(current.nextAnchorOffset==null&&current.nextLine==null)
      deferred.replaceChildren()
      for(const anchor of current.deferredAnchors||[]){
        const option=document.createElement('option');option.value=anchor.id
        option.textContent=anchor.id+' (L'+anchor.startLine+'–'+anchor.endLine+')';deferred.append(option)
      }
      deferred.hidden=open.hidden=!deferred.options.length
      deferred.disabled=open.disabled=jump.disabled=busy
      status.textContent=' L'+current.firstLine+' / '+current.totalLines+' · 差分は表示範囲'
    }
    const move=async(start,offset=0,focus=null,back=false)=>{
      if(busy)return
      if(specEditorViewer?.hasPendingEdit()){status.textContent='編集中の原文を Draft に反映するか取り消してください。';return}
      let errorMessage=''
      busy=true;refresh()
      try{
        const result=await detail.loadWindow(start,offset,focus,lifetime.signal)
        if(lifetime.signal.aborted)return
        if(!specEditorViewer?.setWindow(result,focus))throw Error('編集中の原文を先に処理してください。')
        if(back)history.pop()
        else{
          history.push({firstLine:current.firstLine,anchorOffset:current.anchorOffset,focus:current.focus})
          if(history.length>256)history.shift()
        }
        current=result.window
        // Preserve the requested cursor for backward navigation.
        current={...current,anchorOffset:offset,focus}
      }catch(error){errorMessage=error.message}
      finally{busy=false;if(!lifetime.signal.aborted){refresh();if(errorMessage)status.textContent=errorMessage}}
    }
    prev.onclick=()=>{
      const page=history.at(-1)
      if(page)move(page.firstLine,page.anchorOffset??0,page.focus??null,true)
      else if(current.previousLine!=null)move(current.previousLine,0,null,true)
    }
    next.onclick=()=>current.nextAnchorOffset!=null
      ?move(current.firstLine,current.nextAnchorOffset):move(current.nextLine)
    open.onclick=()=>{if(deferred.value)move(0,0,deferred.value)}
    revealSpecAnchor=id=>move(0,0,id)
    jump.onclick=()=>{
      const value=jumpInput.value.trim()
      if(/^[0-9]{1,10}$/.test(value)&&Number(value)>=1&&Number(value)<=current.totalLines)move(Number(value))
      else if(/^[A-Za-z0-9_:.\-]{1,160}$/.test(value)&&!/^\d+$/.test(value))move(0,0,value)
      else status.textContent='有効な行番号またはアンカーIDを入力してください。'
    }
    refresh()
  }
  const scope=specDraftScope(detail.artifactId)
  const autoLabel=document.createElement('label'),autoCheck=document.createElement('input'),autoStatus=document.createElement('span')
  autoCheck.type='checkbox';autoStatus.setAttribute('role','status')
  autoLabel.append(autoCheck,' このタブで Draft を自動保持 ',autoStatus)
  modal.insertBefore(autoLabel,host)
  const autosave=createDraftAutosave(editor,{write:draft=>!accessRevoked&&sessionSpecDrafts.write(scope,draft),
    remove:()=>!accessRevoked&&sessionSpecDrafts.remove(scope),onStatus:status=>{
      autoStatus.textContent=({saved:'保持済み',pending:'保持待ち',failed:'保持できませんでした。ファイル保存を利用してください。'})[status]
    }})
  autoCheck.onchange=()=>{
    if(autoCheck.checked&&sessionSpecDrafts.has(scope)&&!confirm('保持中の Draft を自動保持で置き換えますか？'))autoCheck.checked=false
    if(!autosave.enable(autoCheck.checked)){autoCheck.checked=false;autosave.enable(false)}
    if(!autoCheck.checked&&!autoStatus.textContent.includes('できません'))autoStatus.textContent='自動保持は無効です'
  }
  const retained=sessionSpecDrafts.read(scope)
  let resumedRetained=false
  // Older snapshots use separate keys. Recovery is explicit and only accepts
  // anchors whose content still matches the current snapshot.
  if(typeof detail.check?.prepareRebase==='function')for(const previous of sessionSpecDrafts.previous(scope)){
    const recover=document.createElement('button'),message=document.createElement('p')
    recover.textContent='旧版 Draft を再適用 · '+previous.snapshotId
    message.setAttribute('role','status')
    recover.onclick=async()=>{
      if(editor.draft.operations.length||specEditorViewer?.hasPendingEdit?.()){
        message.textContent='現在の編集を保持または終了してから再適用してください。';return
      }
      recover.disabled=true
      try{
        const candidate=await detail.check.prepareRebase(previous.draft,lifetime.signal)
        if(lifetime.signal.aborted)return
        if(!confirm('原文が同一のアンカー '+candidate.operations.length+' 件を現行版へ再適用しますか？'))return
        if(specEditorViewer?.hasPendingEdit?.())throw Error('編集中の原文があります。')
        if(editor.state==='read_only')editor.startEdit()
        await restoreSpecDraft(editor,candidate,async draft=>{
          const result=await detail.check(draft,{signal:lifetime.signal})
          if(lifetime.signal.aborted||specEditorViewer?.hasPendingEdit?.())throw Error('編集状態が変わりました。')
          return result
        })
        message.textContent='現行版で再検査して再開しました。旧版のコピーは保持しています。'
        recover.remove();specEditorViewer?.redraw?.()
      }catch(error){if(!lifetime.signal.aborted)message.textContent=error.message}
      finally{recover.disabled=false}
    }
    choices.before(recover,message)
  }
  if(retained&&typeof detail.check==='function'){
    const resume=document.createElement('button');resume.textContent='保持した Draft を再開'
    const forget=document.createElement('button');forget.textContent='保持した Draft を削除'
    const message=document.createElement('p');message.setAttribute('role','status')
    forget.onclick=()=>{
      if(!confirm('保持した Draft を削除しますか？'))return
      if(sessionSpecDrafts.remove(scope)){resume.remove();forget.remove();message.textContent='保持した Draft を削除しました。'}
      else message.textContent='保持領域から削除できませんでした。'
    }
    resume.onclick=async()=>{
      resume.disabled=forget.disabled=true
      try{
        if(editor.state==='read_only')editor.startEdit()
        await restoreSpecDraft(editor,retained,async draft=>{
          const result=await detail.check(draft,{signal:lifetime.signal})
          if(lifetime.signal.aborted||specEditorViewer?.hasPendingEdit?.())
            throw Error('画面または編集中の原文が変わりました。再開をやり直してください。')
          return result
        })
        if(lifetime.signal.aborted)return
        // Keep the recovery copy until the user explicitly replaces or deletes
        // it. A reload after resuming must not lose the only retained draft.
        resumedRetained=true
        resume.remove();forget.remove();message.textContent='Draft を再検査して再開しました。保持したコピーは残しています。'
        specEditorViewer?.redraw?.()
      }catch(error){if(!lifetime.signal.aborted){message.textContent=error.message;resume.disabled=forget.disabled=false}}
    }
    choices.before(resume,forget,message)
  }
  let nextEditor=null
  const finish=()=>{
    const next=nextEditor;nextEditor=null;autosave.dispose();lifetime.abort()
    modal.close();modal.remove();specEditorViewer=null
    if(next)queueMicrotask(()=>window.dispatchEvent(new CustomEvent('sael:open-spec-editor',{detail:next})))
  }
  const requestClose=()=>{
    if(specEditorViewer?.hasPendingEdit?.()){
      choices.hidden=false;choices.replaceChildren()
      const warning=document.createElement('p');warning.setAttribute('role','alert')
      warning.textContent='編集中の原文があります。Draft に反映するか、編集を取り消してから閉じてください。'
      const back=document.createElement('button');back.textContent='編集に戻る';back.onclick=()=>{nextEditor=null;choices.hidden=true}
      choices.append(warning,back);return
    }
    if(autoCheck.checked&&!accessRevoked)autosave.flush()
    if(!editor.draft.operations.length){finish();return}
    choices.hidden=false;choices.replaceChildren()
    for(const [label,action] of [['このセッションで保持',()=>{
      if(sessionSpecDrafts.has(scope)&&!confirm('保持中の Draft を現在の編集内容で置き換えますか？'))return
      if(!sessionSpecDrafts.write(scope,editor.draft)){
        const error=document.createElement('p');error.setAttribute('role','alert')
        error.textContent='保持上限、保存領域、または対象を確認できません。Draft をファイルに保存してください。'
        choices.append(error);return
      }
      finish()
    }],['Draft を保存',()=>{
      const saved=encodeSpecDraft(editor.draft,snapshot.profileId)
      const url=URL.createObjectURL(new Blob([JSON.stringify(saved,null,2)],{type:'application/json'}))
      const a=document.createElement('a');a.href=url;a.download=detail.artifactId+'-draft.json';a.click();URL.revokeObjectURL(url);finish()
    }],['破棄',()=>{
      if((resumedRetained||autoCheck.checked)&&sessionSpecDrafts.has(scope)&&
        (!confirm('再開元の保持した Draft も削除しますか？')||!sessionSpecDrafts.remove(scope)))return
      finish()
    }],['取消',()=>{nextEditor=null;choices.hidden=true}]]){
      const b=document.createElement('button');b.textContent=label;b.onclick=action;choices.append(b)
    }
  }
  close.onclick=requestClose
  modal.addEventListener('sael:request-editor-close',e=>{
    nextEditor=e.detail||null
    requestClose()
  },{signal:lifetime.signal})
  window.addEventListener('beforeunload',e=>{
    if(editor.isUnsaved||specEditorViewer?.hasPendingEdit?.()){
      e.preventDefault();e.returnValue=''
    }
  },{signal:lifetime.signal})
  window.addEventListener('sael:permission-revoked',()=>{
    nextEditor=null;finish()
  },{once:true,signal:lifetime.signal})
  modal.addEventListener('cancel',e=>{e.preventDefault();requestClose()})
  modal.showModal()
})
window.addEventListener('sael:spec-editor-select',event=>{
  const {kind,source,id}=event.detail||{}
  specEditorViewer?.select(kind,source,id)
})
window.addEventListener('sael:open-source-pair',event=>{
  const detail=event.detail
  const match=(path,kind)=>files.filter(file=>file.path===path&&file.artifactKind===kind)
  const specs=match(detail.spec.path,'spec'), rtl=match(detail.rtl.path,'rtl')
  if(specs.length!==1||rtl.length!==1){
    detail.error='選択した原文を一意の登録済みファイルに対応付けられません。'
    return
  }
  detail.complete=(async()=>{
    const position=async(file,selection)=>{
      const query=new URLSearchParams({snapshot:snapshot.snapshotId,artifact:file.id,
        offset:String(selection.offset),version:selection.version})
      const response=await fetch('/api/v1/preview-position?'+query,{headers:{'X-SAEL-Session':snapshot.session||''}})
      if(response.status===409)throw Error('原文の版が変わりました。通常ビューを再読み込みしてください。')
      if(!response.ok)throw Error('原文位置を取得できません。')
      return await response.json()
    }
    const [specPosition,rtlPosition]=await Promise.all([position(specs[0],detail.spec),position(rtl[0],detail.rtl)])
    const point=({line,column})=>({startLine:line,startColumn:column,endLine:line,endColumn:column+1})
    specTabs.openFile(specs[0].id,specPosition.line,point(specPosition))
    artifactTabs.openFile(rtl[0].id,rtlPosition.line,point(rtlPosition))
    detail.opened=true
  })()
})
document.documentElement.dataset.indexReady='true'
window.dispatchEvent(new Event('sael:index-ready'))
if(reloadTarget&&reloadTarget!==current?.id){
  // Offer a verified navigation after startup; never silently select a replacement.
  const notice=$('notice'), restore=document.createElement('button')
  restore.textContent='前回の対象 '+reloadTarget+' を確認'
  restore.onclick=async()=>{
    const target=reloadTarget
    try{
      if(snapshot.windowed&&!known.has(target))await fetchWindow(target)
      const item=known.get(target)||db.get(target)
      if(item?.kind!=='Requirement')throw Error('前回の対象を解決できません。対象を選び直してください。')
      if(await openCatalogItem(target)){reloadTarget=null;restore.remove()}
    }catch(error){notice.textContent=error.message}
  }
  notice.append(' ',restore)
}
try{
  if(sessionStorage.getItem('sael:manual-requirement-continuation:v1')){
    const {takeManualSourceContinuation}=await import('../features/gap-review/manual-requirement.mjs')
    const continuation=takeManualSourceContinuation(snapshot,db)
    if(continuation?.error)$('notice').textContent=continuation.error
    else if(continuation){
      specTabs.openFile(continuation.artifactId,continuation.line)
      $('notice').textContent='原文の続きに移動しました。次の要求範囲を選択してください。'
    }
  }
}catch{$('notice').textContent='原文の続きに移動できませんでした。仕様を選択してください。'}
if(linkState.get('rev')===snapshot.snapshotId&&linkState.get('pin')){
  const pinId=linkState.get('pin'), initial=current.id
  ;(async()=>{
    try{
      if(snapshot.windowed&&!known.has(pinId))await fetchWindow(pinId)
      const item=known.get(pinId)||db.get(pinId)
      if(item?.kind!=='Requirement')throw Error('固定した要求を取得できません。')
      if(current.id===initial&&!pinned){pinned=item;render()}
    }catch(error){$('notice').textContent=error.message}
  })()
}
