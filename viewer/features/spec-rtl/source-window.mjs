// Row bottoms are monotonic even when Markdown rows wrap.
// Bound each preview while keeping every line of a multi-line anchor reachable.
export function anchorPreviewWindow(span,page=0,lines=12){
  const first=Math.max(1,span.startLine-3)
  const count=Math.max(1,Math.ceil((span.endLine-first+1)/lines))
  const index=Math.max(0,Math.min(count-1,page))
  return {first:first+index*lines,index,count}
}

export function renderSourceMetadataFailure(pane, rows, first, retryAction) {
  const status=document.createElement('small'), preview=document.createElement('pre')
  const retry=document.createElement('button')
  status.className='source-preview-status'
  status.setAttribute('role','status')
  status.textContent='原文を表示中 · 紐付け・表示位置の取得に失敗しました。強調表示は未確認です。'
  preview.className='source-loading-preview'
  preview.textContent=rows.map((text,index)=>String(first+index).padStart(6,'0')+'  '+text).join('\n')
  retry.textContent='紐付けを再取得'
  retry.onclick=retryAction
  pane.replaceChildren(status,retry,preview)
}

export function createSelectionLookup(){
  let current=null
  return {
    cancel(){current?.abort();current=null},
    begin(){current?.abort();current=new AbortController();return current.signal},
    isCurrent(signal){return !!current&&current.signal===signal&&!signal.aborted}
  }
}

// Preserve a pointer selection only for the action that captured it.
// Keyboard activation and canceled presses clear the pending capture.
export function createSourceActionSelection(){
  let pending=null
  return {
    remember(action,range){pending={action,range}},
    take(action,capture){
      const saved=pending
      pending=null
      return saved?.action===action&&saved.range?saved.range:capture()
    },
    clear(){pending=null}
  }
}

export function firstRowAfter(count,bottomAt,top) {
  let lo=0,hi=count
  while(lo<hi) {
    const mid=Math.floor((lo+hi)/2)
    if(bottomAt(mid)>top)hi=mid
    else lo=mid+1
  }
  return lo<count?lo:-1
}

const foldedRowLists=new WeakMap()
// Folding publishes its visible rows once per paint. Scrolling can then
// binary-search them without walking the source DOM on every frame.
export function setFoldedSourceRows(pane,rows){
  if(!rows){foldedRowLists.delete(pane);return}
  foldedRowLists.set(pane,{rows,first:pane.firstElementChild,count:pane.childElementCount})
}
export function visibleFoldedSourceRows(pane){
  const entry=foldedRowLists.get(pane)
  if(entry&&entry.first===pane.firstElementChild&&entry.count===pane.childElementCount)return entry.rows
  return pane.querySelectorAll('[data-source-line]:not(.sv-fold-hidden)')
}

// Locate the first unobscured source row without scanning the mounted window.
export function visibleSourcePosition(pane,first=1){
  if(!pane.getClientRects().length)return null
  const bounds=pane.getBoundingClientRect()
  const base=Number(pane.firstElementChild?.classList.contains('paging')||false)
  const header=base?pane.firstElementChild.getBoundingClientRect().height:0
  // Folded rows have zero rectangles and break the monotonic ordering needed
  // by the binary search. Search only mounted, visible source rows in that case.
  const rows=pane.classList?.contains('sv-has-folded')?
    visibleFoldedSourceRows(pane):null
  const count=rows?rows.length:pane.children.length-base
  const at=i=>rows?rows[i]:pane.children[base+i]
  const index=firstRowAfter(count,i=>at(i).getBoundingClientRect().bottom,bounds.top+header)
  const row=index>=0?at(index):null
  if(!row?.matches('.row,.raw'))return null
  return {line:Number(row.dataset.sourceLine)||first+index,
    scroll:[pane.scrollLeft,row.getBoundingClientRect().top-bounds.top]}
}

export function centerScrollDelta(row,pane,headerHeight=0){
  const top=pane.top+headerHeight
  if(row.top>=top&&row.bottom<=pane.bottom)return 0
  return row.top-top-(pane.bottom-top-(row.bottom-row.top))/2
}

// Keep the requested number of surrounding source lines visible when space
// permits. Clamp the margin in short panes so the target remains visible.
export function contextScrollDelta(row,pane,headerHeight=0,lines=0){
  if(!lines)return centerScrollDelta(row,pane,headerHeight)
  const top=pane.top+headerHeight, bottom=pane.bottom
  const height=Math.max(0,row.bottom-row.top)
  const margin=Math.min(height*lines,Math.max(0,(bottom-top-height)/2))
  if(row.top>=top+margin&&row.bottom<=bottom-margin)return 0
  if(row.top<top+margin)return row.top-top-margin
  return row.bottom-bottom+margin
}

// Keep the start of a linked expression visible even when it exceeds the
// pane width. A fully visible expression should not disturb horizontal scroll.
export function focusHorizontalDelta(mark,pane){
  const margin=Math.min(24,Math.max(0,(pane.right-pane.left)/10))
  const left=pane.left+margin, right=pane.right-margin
  if(right<=left)return 0
  if(mark.left>=left&&mark.left<right&&(mark.right<=right||mark.right-mark.left>right-left))return 0
  return mark.left-left
}

// Measure all panes before changing any scroll positions, avoiding a layout
// pass for each pane during a linked jump.
export function createPaneCenterQueue(requestFrame=callback=>requestAnimationFrame(callback)){
  const pending=new Map()
  let scheduled=false
  const enqueue=(pane,row,controls,isCurrent=()=>true,contextLines=0)=>{
    if(!row)return
    pending.set(pane,{row,controls,isCurrent,contextLines})
    if(scheduled)return
    scheduled=true
    requestFrame(()=>{
      scheduled=false
      const changes=[]
      for(const [pane,{row,controls,isCurrent,contextLines}] of pending){
        if(!isCurrent()||!pane.contains(row))continue
        const box=row.getBoundingClientRect(), bounds=pane.getBoundingClientRect()
        const header=controls?pane.firstElementChild.getBoundingClientRect().height:0
        const delta=contextScrollDelta(box,bounds,header,contextLines)
        const mark=row.classList?.contains('row')?row.querySelector('mark'):null
        const horizontal=mark?focusHorizontalDelta(mark.getBoundingClientRect(),bounds):0
        if(delta||horizontal)changes.push([pane,delta,horizontal])
      }
      pending.clear()
      for(const [pane,delta,horizontal] of changes){
        if(delta)pane.scrollTop+=delta
        if(horizontal)pane.scrollLeft+=horizontal
      }
    })
  }
  enqueue.cancel=pane=>pending.delete(pane)
  enqueue.pending=pane=>pending.has(pane)
  return enqueue
}

// Manual scrolling takes priority over a pending automatic jump.
export function cancelCenterOnUserInput(pane,center){
  const cancel=()=>center.cancel(pane)
  const onKey=event=>{
    if(['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','PageUp','PageDown','Home','End',' '].includes(event.key))cancel()
  }
  for(const type of ['wheel','touchstart','pointerdown'])pane.addEventListener(type,cancel,{passive:true})
  pane.addEventListener('keydown',onKey)
  return ()=>{
    for(const type of ['wheel','touchstart','pointerdown'])pane.removeEventListener(type,cancel)
    pane.removeEventListener('keydown',onKey)
  }
}

// Return the old row index only for unchanged source text in the overlap.
export function reusableWindowRow(previousFirst,previousRows,first,rows,index){
  const oldIndex=first+index-previousFirst
  return oldIndex>=0&&oldIndex<previousRows.length&&previousRows[oldIndex]===rows[index]
    ?oldIndex:-1
}

// Sliding a window usually retains most rows in their existing order.
// Leave those nodes attached so focus, selection and layout survive scrolling.
export function reconcileSourceRows(pane,nodes){
  const wanted=new Set(nodes)
  for(const child of Array.from(pane.children))if(!wanted.has(child))child.remove()
  let cursor=pane.firstElementChild
  for(const node of nodes){
    if(node===cursor)cursor=cursor.nextElementSibling
    else pane.insertBefore(node,cursor)
  }
}

// Group changed source lines into half-open runs for a single HTML parse per
// run. Unchanged rows retain their DOM identity and keyboard focus.
export function dirtyRowRuns(lines,first,count){
  const ordered=[...new Set(lines)].filter(n=>Number.isInteger(n)&&n>=first&&n<first+count).sort((a,b)=>a-b)
  const runs=[]
  for(const line of ordered){
    const last=runs[runs.length-1]
    if(last&&last[1]===line)last[1]++
    else runs.push([line,line+1])
  }
  return runs
}

// Compare packed paint intervals in place. Expanding every visible interval
// into an anchor object can dominate a dense line even in a small viewport.
export function samePackedHighlightWindow(before,after,first,last){
  if(!before?.packed||!after?.packed||last<first)return false
  if(before===after)return true
  const a=before.packed,b=after.packed
  function seek(p){
    let lo=0,hi=p.length/4
    while(lo<hi){
      const mid=(lo+hi)>>>1,i=mid*4
      if(p[i+2]<first||(p[i+2]===first&&p[i+3]<=1))lo=mid+1
      else hi=mid
    }
    return lo*4
  }
  let i=seek(a),j=seek(b)
  while(i<a.length&&a[i]<=last&&j<b.length&&b[j]<=last){
    if(a[i]!==b[j]||a[i+1]!==b[j+1]||a[i+2]!==b[j+2]||a[i+3]!==b[j+3])return false
    i+=4;j+=4
  }
  return !(i<a.length&&a[i]<=last)&&!(j<b.length&&b[j]<=last)
}

export function samePackedHighlightLine(before,after,line,columns){
  if(!before?.packed||!after?.packed)return null
  const a=before.packed,b=after.packed
  function seek(p){
    let lo=0,hi=p.length/4
    while(lo<hi){
      const mid=Math.floor((lo+hi)/2),i=mid*4
      if(p[i+2]<line||(p[i+2]===line&&p[i+3]<=1))lo=mid+1
      else hi=mid
    }
    return lo*4
  }
  function present(p,i){
    return i<p.length&&(p[i]<line||(p[i]===line&&p[i+1]<columns+1))
  }
  let i=seek(a),j=seek(b)
  while(present(a,i)&&present(b,j)){
    const startA=a[i]===line?a[i+1]:0,startB=b[j]===line?b[j+1]:0
    const endA=a[i+2]===line?a[i+3]:columns+1,endB=b[j+2]===line?b[j+3]:columns+1
    if(startA!==startB||endA!==endB)return false
    i+=4;j+=4
  }
  return !present(a,i)&&!present(b,j)
}

// Compare paint coverage only in the mounted window. Indexes may contain
// millions of spans, while the window contains only a few hundred rows.
export function changedHighlightRows(before,after,first,rows,truncated,visibleHighlights,candidateLines=null){
  const dirty=new Set()
  if(before===after)return dirty
  function compare(i){
    if(i<0||i>=rows.length)return
    const line=first+i, columns=truncated?.has(line)?Number.MAX_SAFE_INTEGER:
      Math.min(sourceColumnLength(rows[i]),4096)
    const same=samePackedHighlightLine(before,after,line,columns)
    if(same!==null){if(!same)dirty.add(line);return}
    const a=visibleHighlights(before,line,columns), b=visibleHighlights(after,line,columns)
    if(a.length!==b.length){dirty.add(line);return}
    for(let j=0;j<a.length;j++){
      const x=a[j].snapshot.span, y=b[j].snapshot.span
      const startX=x.startLine===line?x.startColumn:0, startY=y.startLine===line?y.startColumn:0
      const endX=x.endLine===line?x.endColumn:columns+1, endY=y.endLine===line?y.endColumn:columns+1
      if(startX!==startY||endX!==endY){dirty.add(line);return}
    }
  }
  if(candidateLines){for(const line of candidateLines)compare(line-first)}
  else for(let i=0;i<rows.length;i++)compare(i)
  return dirty
}

// Candidate previews remain separate from approved relationship following.
export function candidatePreviewOwner(kind,current,pinned,pattern,checkpoint){
  return kind==='rtl'?['rtl',pinned||current].join('|'):
    [current,kind,pattern||'',checkpoint||''].join('|')
}

export function rtlPreviewMode(impact,{follow,enabled,explicit,kind}){
  const hasCandidate=!!impact.previewAnchor&&!impact.followAnchor
  const candidate=hasCandidate&&enabled?impact.previewAnchor:null
  const anchor=kind==='rtl'&&!explicit?((follow?impact.followAnchor:null)||candidate):null
  return {hasCandidate,anchor,candidateShown:!!anchor&&anchor===candidate}
}

// A parent may list child endpoints, but automatic follow requires a direct
// approved link. Proposed endpoints are offered for explicit selection.
export function preferRtlEndpoint(owner,requirement,state,key,previous){
  if(state!=='proposed'&&(state!=='approved'||owner!==requirement))return false
  if(!previous)return true
  for(let i=0;i<key.length;i++){
    if(key[i]!==previous[i])return key[i]<previous[i]
  }
  return false
}

// Following a requirement must never present an unrelated file as its comparison source.
export function comparisonSourceFile({jump,explicit,anchor,follow,mounted,fallback}){
  return jump||explicit?.artifact||anchor?.artifact||(follow?null:mounted||fallback)||null
}

// Resolve initial artifacts once per snapshot. Prefer an unambiguous top
// module mapping, then profile source order, then catalog order.
export function createDefaultArtifactLookup(files,orderedSources=[],{components=[],topModules=[],profileId}={}){
  const first=new Map(), rtlByPath=new Map()
  const rtlIds=new Set(), byModule=new Map()
  const pathKey=path=>String(path||'').replace(/\\/g,'/').replace(/^\.\/+/, '')
  for(const file of files){
    if(!first.has(file.artifactKind))first.set(file.artifactKind,file.id)
    if(file.artifactKind==='rtl'){
      rtlIds.add(file.id)
      const path=pathKey(file.path)
      rtlByPath.set(path,rtlByPath.has(path)?null:file.id)
    }
  }
  for(const source of orderedSources){
    const id=rtlByPath.get(pathKey(source))
    if(id){first.set('rtl',id);break}
  }
  for(const component of components){
    if(profileId&&component.profiles&&!component.profiles.includes(profileId))continue
    const rtl=component.extensions?.semiconductor
    if(!rtl?.rtlModule||!rtlIds.has(rtl.rtlArtifactId))continue
    const previous=byModule.get(rtl.rtlModule)
    byModule.set(rtl.rtlModule,previous===undefined||previous===rtl.rtlArtifactId?rtl.rtlArtifactId:null)
  }
  for(const module of topModules){
    const id=byModule.get(module)
    if(id){first.set('rtl',id);break}
  }
  return kind=>first.get(kind)
}

// Prefer a leaf with a readable source location for the first comparison.
// The catalog is already ordered by ID, so selection is reproducible.
export function initialRequirement(records){
  let first=null, child=null
  for(const record of records){
    if(record.kind!=='Requirement')continue
    if(!first)first=record
    if(record.parent&&record.sourcePreview?.valid)return record
    if(record.parent&&!child)child=record
  }
  return child||first
}

export function verificationPreviewMode(approved,candidate,{follow,enabled,explicit}){
  const anchor=!explicit?((follow?approved:null)||(!approved&&enabled?candidate:null)):null
  return {anchor,candidateShown:!!anchor&&!approved,hasCandidate:!approved&&!!candidate}
}

// Restore an explicit source search location only within the same snapshot.
// URLs contain identifiers and coordinates, never source text or paths.
export function restoreSourceJump(params,snapshotId,lookup){
  if(params.get('rev')!==snapshotId)return null
  const id=params.get('file')
  if(!id||!/^[A-Z][A-Z0-9_-]*$/.test(id))return null
  const file=lookup(id)
  if(file?.kind!=='Artifact'||!Number.isSafeInteger(file.lines)||file.lines<1||
    !['spec','rtl','test','uvm','sva','checker','coverage'].includes(file.artifactKind))return null
  const values=['sl','sc','el','ec'].map(key=>{
    const raw=params.get(key)
    return raw&&/^[1-9][0-9]{0,7}$/.test(raw)?Number(raw):0
  })
  const [startLine,startColumn,endLine,endColumn]=values
  if(values.some(n=>!n)||endLine>file.lines||startLine>endLine||
    (startLine===endLine&&startColumn>=endColumn))return null
  return {id:'JUMP-'+id,artifact:id,kind:'Anchor',snapshot:{span:{startLine,startColumn,endLine,endColumn}}}
}

// An omitted hash is allowed for ID-only links in the current snapshot.
// A supplied hash must agree with the current artifact before navigation.
export function sourceJumpMatchesArtifact(detail,artifact){
  return !!artifact&&(!detail?.hash||detail.hash===artifact.hash)
}

export function validSourceJumpSpan(span,lines){
  if(!span||![span.startLine,span.startColumn,span.endLine,span.endColumn]
    .every(n=>Number.isSafeInteger(n)&&n>0))return false
  return span.endLine>=span.startLine&&
    (span.endLine!==span.startLine||span.endColumn>span.startColumn)&&
    (!Number.isInteger(lines)||span.endLine<=lines)
}

// Keep a viewport-sized working set plus the 32-row overlap. The panes share
// the viewport with the workbench chrome, so use a conservative density.
export function sourcePageForViewport(wirePage,height){
  // At very tall viewports one pane can occupy most of the screen.
  // Account for the shorter Markdown line height as well as code rows.
  return Math.min(wirePage,Math.max(56,Math.ceil(height/40)+32,Math.ceil(Math.max(0,height-260)/21)+16))
}
export function sourceWindowStep(page){return Math.max(1,page-32)}

// A fast scrollbar jump can leave the first visible row outside the usual
// overlap. Keep that row in the next window so its pixel offset can be kept.
export function slidingSourceFirst(first,anchor,lines,page,direction){
  const last=Math.max(1,lines-page+1)
  const wanted=first+direction*sourceWindowStep(page)
  const aligned=direction>0?Math.min(wanted,anchor):Math.max(wanted,anchor-page+1)
  return Math.max(1,Math.min(last,aligned))
}

// Source columns count Unicode code points, while String.length counts UTF-16 units.
export function sourceColumnLength(text){
  if(!/[\uD800-\uDBFF]/.test(text))return text.length
  return sourceColumns(text).length
}

// ASCII and BMP text already use the same offsets as Unicode columns. Build
// a mapping only for lines containing surrogate pairs.
export function sourceColumnOffsets(text){
  if(!/[\uD800-\uDBFF]/.test(text))return null
  const offsets=[0]
  let position=0
  for(const character of text){position+=character.length;offsets.push(position)}
  return offsets
}

// Sparse code-point checkpoints avoid allocating one JS number per character
// for long Unicode source lines. DOM slices still use exact UTF-16 offsets.
// Repainting a selected Unicode line should reuse its checkpoints. Bound
// retained strings and checkpoint arrays so scrolling large files stays bounded.
const unicodeColumns=new Map()
let unicodeColumnBytes=0
const unicodeColumnBudget=2*1024*1024
// ASCII/BMP column conversion depends only on length, not the source text.
// Reuse these small objects across repaint windows without retaining text.
const plainColumns=new Map()
function plainSourceColumns(length){
  let columns=plainColumns.get(length)
  if(columns){plainColumns.delete(length);plainColumns.set(length,columns);return columns}
  const clamp=n=>Math.max(0,Math.min(length,n))
  columns=Object.freeze({length,offsetAt:clamp,columnAt:clamp,slice(start,first,last){
    const from=Math.max(0,first-start),to=Math.min(length,last-start)
    return from<to?{from,to}:null
  }})
  plainColumns.set(length,columns)
  if(plainColumns.size>256)plainColumns.delete(plainColumns.keys().next().value)
  return columns
}
export function sourceColumns(text){
  if(!/[\uD800-\uDBFF]/.test(text)){
    return plainSourceColumns(text.length)
  }
  const cached=unicodeColumns.get(text)
  if(cached){unicodeColumns.delete(text);unicodeColumns.set(text,cached);return cached.columns}
  const stride=256, checkpoints=[0]
  // Skip BMP runs in the native regexp engine. Only paired surrogates
  // consume an extra UTF-16 unit; unpaired surrogates remain single columns.
  const pairs=/[\uD800-\uDBFF][\uDC00-\uDFFF]/g
  let pair,extra=0,next=stride
  while((pair=pairs.exec(text))!==null){
    const before=pair.index-extra
    while(next<=before){checkpoints.push(next+extra);next+=stride}
    extra++
  }
  const length=text.length-extra
  while(next<=length){checkpoints.push(next+extra);next+=stride}
  let previousColumn=0, previousOffset=0
  function offsetAt(column){
    column=Math.max(0,Math.min(length,column))
    const block=Math.floor(column/stride)
    let pos=checkpoints[block], at=block*stride
    if(previousColumn>=at&&previousColumn<=column){at=previousColumn;pos=previousOffset}
    let remaining=column-at
    while(remaining--){
      const code=text.codePointAt(pos)
      pos+=code>0xffff?2:1
    }
    previousColumn=column;previousOffset=pos
    return pos
  }
  function columnAt(utf16Offset){
    const offset=Math.max(0,Math.min(text.length,utf16Offset))
    let lo=0,hi=checkpoints.length
    while(lo+1<hi){const mid=(lo+hi)>>>1;if(checkpoints[mid]<=offset)lo=mid;else hi=mid}
    let pos=checkpoints[lo],column=lo*stride
    while(pos<offset){
      const size=text.codePointAt(pos)>0xffff?2:1
      if(pos+size>offset)break
      pos+=size;column++
    }
    return column
  }
  const columns={length,offsetAt,columnAt,slice(start,first,last){
    const from=Math.max(0,first-start),to=Math.min(length,last-start)
    return from<to?{from:offsetAt(from),to:offsetAt(to)}:null
  }}
  const bytes=2*text.length+8*checkpoints.length+128
  if(text.length>512&&bytes<=unicodeColumnBudget){
    while(unicodeColumns.size&&(unicodeColumnBytes+bytes>unicodeColumnBudget||unicodeColumns.size>=128)){
      const oldest=unicodeColumns.keys().next().value
      unicodeColumnBytes-=unicodeColumns.get(oldest).bytes;unicodeColumns.delete(oldest)
    }
    unicodeColumns.set(text,{columns,bytes});unicodeColumnBytes+=bytes
  }
  return columns
}

// A bounded inline excerpt keeps a linked column visible in the comparison
// pane even when the source line exceeds the normal preview limit.
export function linkedColumnExcerpt(text,start,span,line,limit=512){
  const chars=[]
  for(const character of text){
    if(chars.length>=limit)break
    chars.push(character)
  }
  const from=Math.max(0,Math.min(chars.length,span.startLine===line?span.startColumn-start:0))
  const to=Math.max(from,Math.min(chars.length,span.endLine===line?span.endColumn-start:chars.length))
  return [chars.slice(0,from).join(''),chars.slice(from,to).join(''),chars.slice(to).join('')]
}

// Page through a linked range on a long physical line without rendering it all.
export function linkedColumnPage(text,start,span,line,limit=512){
  const first=linkedSpanFirstColumn(span,line)
  const available=sourceColumnLength(text)
  const end=Math.min(start+available,span.endLine===line?span.endColumn:Infinity)
  return {parts:linkedColumnExcerpt(text,start,span,line,limit),
    previous:start>first?Math.max(first,start-limit):null,
    next:start+limit<end?start+limit:null}
}

// Subsequent lines begin at column one. The exclusive end may be the
// beginning of the following line, which is outside the linked range.
export function linkedSpanFirstColumn(span,line){
  return line===span.startLine?Math.max(1,span.startColumn-24):1
}
export function linkedSpanLastLine(span){
  return Math.max(span.startLine,span.endLine-(span.endColumn===1?1:0))
}

// Source spans use one-based columns and an exclusive end coordinate.
export function spanTouchesLine(span,line){
  return !!span&&line>=span.startLine&&line<=span.endLine&&
    (line!==span.endLine||span.endColumn>1)
}

export function sourceWindowFirst(target,lines,page){
  const step=sourceWindowStep(page), lead=Math.floor((page-step)/2)
  return Math.max(1,Math.min(lines-page+1,Math.floor((target-1)/step)*step-lead))
}

// Source maps are immutable within the viewer snapshot. Sliding windows
// overlap heavily, so reuse covered lines and request only the gaps.
export function sourceMapCoverage(cache,artifact,first,count){
  const end=first+count, windows=[]
  for(const [key,lines] of cache){
    const [owner,a,n]=key.split('/')
    const start=Number(a), stop=start+Number(n)
    if(owner===artifact&&start<end&&stop>first&&Number.isSafeInteger(start)&&Number.isSafeInteger(stop))
      windows.push({start,stop,lines})
  }
  windows.sort((a,b)=>a.start-b.start||b.stop-a.stop)
  const lines=new Set(), missing=[]
  let cursor=first, i=0
  while(cursor<end){
    let best=null
    while(i<windows.length&&windows[i].start<=cursor){
      const window=windows[i++]
      if(window.stop>cursor&&(!best||window.stop>best.stop))best=window
    }
    if(!best){
      const next=Math.min(end,windows[i]?.start??end)
      missing.push([cursor,next]);cursor=next
      continue
    }
    const stop=Math.min(end,best.stop)
    for(const line of best.lines)if(line>=cursor&&line<stop)lines.add(line)
    cursor=stop
  }
  return {lines,missing}
}

// Only small, explicit sets can safely identify a reusable rendered window.
export function sourceWindowKey(artifact,hash,first,active,formatted,index,search){
  if(index?.packed||search||active.length>16)return null
  return JSON.stringify([artifact,hash,first,formatted,active.map(a=>{
    const s=a.snapshot?.span
    return [a.id,s?.startLine,s?.startColumn,s?.endLine,s?.endColumn]
  })])
}

// The input ranges and owner identify the immutable display request before
// resolving its metadata. Keep the same key for lookup and storage.
export function detachedSourceKey(artifact,hash,first,active,formatted,search,page,primary,owner){
  const key=sourceWindowKey(artifact,hash,first,active,formatted,null,search)
  return key?JSON.stringify([key,page,primary||'',owner||'']):null
}

// Preserve the stable range array across repeated visits to the same explicit
// endpoint. The selected endpoint can be a proposal alongside approved ranges.
const primaryRangeSets=new WeakMap()
export function withPrimaryRange(ranges,anchor,owners=null){
  if(!anchor?.valid)return ranges
  let entry=primaryRangeSets.get(ranges)
  if(!entry){
    entry={ids:new Set(ranges.map(range=>range.id)),anchor:null,result:null}
    primaryRangeSets.set(ranges,entry)
  }
  if(entry.ids.has(anchor.id))return ranges
  // Retain only the latest extra range instead of a full array per visited anchor.
  if(entry.anchor!==anchor){entry.anchor=anchor;entry.result=[anchor,...ranges]}
  const owner=owners?.get(ranges)
  if(owner)owners.set(entry.result,owner)
  return entry.result
}

// A selected span belongs only to its original artifact. Other panes may
// contain the same line numbers and must never inherit its decoration.
export function primaryPaintSpan(primary,artifact){
  return primary?.artifact===artifact?primary.snapshot?.span||null:null
}

// Preserve an explicitly selected range alongside a separately fetched paint
// window. The window may contain approved links only.
export function includePrimaryPaint(matched,primary,artifact,line){
  const span=primary?.snapshot?.span
  if(primary?.artifact===artifact&&spanTouchesLine(span,line)&&!matched.some(s=>
    s.startLine===span.startLine&&s.startColumn===span.startColumn&&
    s.endLine===span.endLine&&s.endColumn===span.endColumn))matched.push(span)
}

// Bound source retention by estimated UTF-16 payload and row overhead.
// Map insertion order supplies least-recently-used eviction.
// Speculative reads must release their slots when the user changes context.
// Shared transports remain alive while a foreground consumer still needs them.
export function createPrefetchSlots(limit=3){
  const active=new Map()
  return {
    get size(){return active.size},
    run(key,task){
      if(active.has(key)||active.size>=limit)return false
      const controller=new AbortController()
      active.set(key,controller)
      Promise.resolve().then(()=>{
        if(!controller.signal.aborted)return task(controller.signal)
      }).catch(()=>{}).finally(()=>{
        if(active.get(key)===controller)active.delete(key)
      })
      return true
    },
    cancel(){
      const previous=[...active.values()]
      active.clear()
      for(const controller of previous)controller.abort()
    }
  }
}

export function createSourcePageCache({maxBytes=2*1024*1024,maxPages=8}={}){
  const entries=new Map()
  let bytes=0
  function remove(key){
    const entry=entries.get(key)
    if(!entry)return false
    bytes-=entry.bytes
    return entries.delete(key)
  }
  return {
    get size(){return entries.size},
    get bytes(){return bytes},
    has:key=>entries.has(key),
    get(key){
      const entry=entries.get(key)
      if(!entry)return undefined
      entries.delete(key)
      entries.set(key,entry)
      return entry.rows
    },
    delete:remove,
    set(key,rows){
      const size=rows.reduce((n,row)=>n+16+2*row.length,0)
      remove(key)
      if(size>maxBytes||maxPages<1)return
      while(entries.size&&(entries.size>=maxPages||bytes+size>maxBytes))
        remove(entries.keys().next().value)
      entries.set(key,{rows,bytes:size})
      bytes+=size
    }
  }
}

// Detached windows retain entire DOM trees. Bound their estimated cost as
// well as their count so token-dense RTL cannot retain four huge trees.
export function createDetachedWindowCache({maxBytes=4*1024*1024,maxEntries=4}={}){
  const entries=new Map()
  let bytes=0
  function remove(key){
    const entry=entries.get(key)
    if(!entry)return false
    bytes-=entry.bytes
    return entries.delete(key)
  }
  return {
    get size(){return entries.size},
    get bytes(){return bytes},
    has:key=>entries.has(key),
    view:key=>entries.get(key)?.view,
    get(key){
      const entry=entries.get(key)
      if(!entry)return undefined
      entries.delete(key);entries.set(key,entry)
      return entry.nodes
    },
    delete:remove,
    set(key,nodes,rows,syntaxTokens,view=null){
      remove(key)
      // Estimate text, row elements and syntax token elements. This is a
      // retention budget, not a browser heap measurement.
      let size=2*key.length+nodes.length*96
      for(let i=0;i<rows.length;i++)
        size+=2*rows[i].length+192+96*(syntaxTokens?.[i]?.length||0)
      if(size>maxBytes||maxEntries<1)return
      while(entries.size&&(entries.size>=maxEntries||bytes+size>maxBytes))
        remove(entries.keys().next().value)
      entries.set(key,{nodes,bytes:size,view});bytes+=size
    }
  }
}

// Prefetch is independent of a selection's lifetime. A cancelled consumer must
// stop waiting without cancelling a prefetch that another pane may still use.
// Contexts contain only lexer state and a versioned key. Retain more of them
// than source pages so revisiting a working set does not refetch each state.
export function createSvContextCache(fetchContext,{maxEntries=256,maxPending=3}={}){
  const values=new Map(), pending=new Map(), warming=new Set()
  const keyOf=(file,first)=>[file.id,file.hash,first].join('/')
  const aborted=signal=>signal?.reason||new DOMException('Aborted','AbortError')
  function remember(key,value){
    values.delete(key)
    if(maxEntries<1)return value
    while(values.size>=maxEntries)values.delete(values.keys().next().value)
    values.set(key,value);return value
  }
  function waitFor(flight,key,signal){
    flight.users++
    return new Promise((resolve,reject)=>{
      let released=false
      const release=()=>{
        if(released)return
        released=true
        signal?.removeEventListener('abort',cancel)
        flight.users--
        if(!flight.users&&!flight.done){
          if(pending.get(key)===flight)pending.delete(key)
          flight.controller.abort()
        }
      }
      const cancel=()=>{release();reject(aborted(signal))}
      signal?.addEventListener('abort',cancel,{once:true})
      flight.promise.then(value=>{release();resolve(value)},error=>{release();reject(error)})
    })
  }
  async function read(file,first,signal){
    if(signal?.aborted)throw aborted(signal)
    const key=keyOf(file,first)
    if(values.has(key))return remember(key,values.get(key))
    let flight=pending.get(key)
    if(!flight){
      const controller=new AbortController()
      flight={controller,users:0,done:false}
      pending.set(key,flight)
      let request
      try{request=Promise.resolve(fetchContext(file,first,controller.signal))}
      catch(error){request=Promise.reject(error)}
      const finish=()=>{
        flight.done=true
        if(pending.get(key)===flight)pending.delete(key)
      }
      flight.promise=request.then(value=>{
        finish()
        if(!controller.signal.aborted)remember(key,value)
        return value
      },error=>{finish();throw error})
    }
    return waitFor(flight,key,signal)
  }
  function warm(file,first){
    const key=keyOf(file,first)
    if(first<=1||values.has(key)||pending.has(key)||warming.size>=maxPending)return
    warming.add(key)
    read(file,first).finally(()=>warming.delete(key)).catch(()=>{})
  }
  return {read,warm}
}

// Bound source transports across navigation and speculative reads. Foreground
// work takes the next free slot; canceled transports keep their slot until
// they actually settle, even if the transport ignores its abort signal.
export function createSourceReadScheduler({limit=8,backgroundLimit=3,maxQueued=64,foregroundBurst=16,
  clock=()=>performance.now(),onTiming=null}={}){
  if(!Number.isSafeInteger(limit)||limit<1||!Number.isSafeInteger(backgroundLimit)||backgroundLimit<1||
     backgroundLimit>limit||!Number.isSafeInteger(maxQueued)||maxQueued<0||
     !Number.isSafeInteger(foregroundBurst)||foregroundBurst<1)throw RangeError('Invalid source read limits')
  const queue=new Set()
  let active=0,backgroundActive=0,foregroundStarts=0
  const abortError=signal=>signal?.reason||new DOMException('Aborted','AbortError')
  function timing(job,phase,outcome,ms){
    // Metrics never include source URLs, artifact IDs or response content.
    if(onTiming&&Number.isFinite(ms)&&ms>=0){
      try{onTiming({phase,outcome,background:job.background,ms})}catch{}
    }
  }
  function start(job){
    queue.delete(job);job.started=true;active++
    if(onTiming){job.startedAt=clock();timing(job,'queue','started',job.startedAt-job.queuedAt)}
    if(job.background){backgroundActive++;foregroundStarts=0}
    else foregroundStarts=Math.min(foregroundBurst,foregroundStarts+1)
    let result
    try{result=job.task()}catch(error){result=Promise.reject(error)}
    Promise.resolve(result).then(value=>{
      if(onTiming)timing(job,'transport','completed',clock()-job.startedAt)
      job.resolve(value)
    },error=>{
      if(onTiming)timing(job,'transport',job.signal.aborted?'cancelled':'failed',clock()-job.startedAt)
      job.reject(error)
    }).finally(()=>{
      job.signal.removeEventListener('abort',job.abort)
      job.finished=true
      active--
      if(job.background)backgroundActive--
      pump()
    })
  }
  function pump(){
    while(active<limit&&queue.size){
      let next
      // Bound starvation during sustained navigation while retaining priority
      // for interactive reads in the normal case.
      if(foregroundStarts>=foregroundBurst&&backgroundActive<backgroundLimit)
        for(const job of queue)if(job.background){next=job;break}
      if(!next)for(const job of queue)if(!job.background){next=job;break}
      if(!next&&backgroundActive<backgroundLimit)next=queue.values().next().value
      if(!next)break
      start(next)
    }
  }
  return {
    schedule(task,signal,background=false){
      let resolve,reject
      const promise=new Promise((yes,no)=>{resolve=yes;reject=no})
      const job={task,signal,background,resolve,reject,started:false,queuedAt:onTiming?clock():0}
      const abort=()=>{
        if(!job.started&&queue.delete(job)){
          if(onTiming)timing(job,'queue','cancelled',clock()-job.queuedAt)
          reject(abortError(signal))
        }
      }
      job.abort=abort
      if(signal.aborted)reject(abortError(signal))
      else{
        const mustQueue=active>=limit||background&&backgroundActive>=backgroundLimit
        if(mustQueue&&queue.size>=maxQueued){
          // A queued speculative read must never block a user navigation.
          const victim=!background?[...queue].reverse().find(item=>item.background):null
          if(!victim){reject(Error('Source read queue is full'));return {promise,promote(){}}}
          queue.delete(victim);victim.signal.removeEventListener('abort',victim.abort)
          if(onTiming)timing(victim,'queue','displaced',clock()-victim.queuedAt)
          victim.reject(Error('Speculative source read displaced'))
        }
        signal.addEventListener('abort',abort,{once:true})
        queue.add(job);pump()
      }
      return {promise,promote(){
        if(!job.background)return
        job.background=false
        if(job.started&&!job.finished)backgroundActive--
        pump()
      }}
    }
  }
}

// Warm reads are shared with navigation. Canceling a navigation leaves the
// bounded warm read available to another consumer of the same immutable URL.
export function createSourceRowLoader(pages,fetchRows,{maxWarm=3,maxOversized=128,onTiming=null}={}){
  const pending=new Map(), flights=new Map(), oversized=new Set()
  const scheduler=createSourceReadScheduler({backgroundLimit:Math.max(1,Math.min(3,maxWarm)),onTiming})
  function sharedRead(url,signal,background=false){
    if(signal?.aborted)return Promise.reject(signal.reason||new DOMException('Aborted','AbortError'))
    let flight=flights.get(url)
    if(!flight){
      const controller=new AbortController()
      flight={controller,users:0,done:false}
      flights.set(url,flight)
      flight.scheduled=scheduler.schedule(()=>fetchRows(url,controller.signal),controller.signal,background)
      try{flight.promise=flight.scheduled.promise.then(result=>{
        // URLs include the source hash and first line. A size rejection is
        // stable for that version, so subsequent reads can use the preview.
        if(result?.status===422&&maxOversized>0){
          oversized.delete(url);oversized.add(url)
          while(oversized.size>maxOversized)oversized.delete(oversized.values().next().value)
        }
        return result
      })}
      catch(error){flight.promise=Promise.reject(error)}
      const finish=()=>{
        flight.done=true
        if(flights.get(url)===flight)flights.delete(url)
      }
      flight.promise.then(finish,finish)
    }
    if(!background)flight.scheduled.promote()
    flight.users++
    return new Promise((resolve,reject)=>{
      let released=false
      const release=()=>{
        if(released)return
        released=true
        signal?.removeEventListener('abort',abort)
        flight.users--
        if(!flight.users&&!flight.done){
          if(flights.get(url)===flight)flights.delete(url)
          flight.controller.abort()
        }
      }
      const abort=()=>{release();reject(signal.reason||new DOMException('Aborted','AbortError'))}
      signal?.addEventListener('abort',abort,{once:true})
      flight.promise.then(value=>{release();resolve(value)},error=>{release();reject(error)})
    })
  }
  return {
    read(url,signal){
      if(signal?.aborted)return Promise.reject(signal.reason||new DOMException('Aborted','AbortError'))
      if(pages.has(url))return Promise.resolve({status:200,rows:pages.get(url)})
      if(oversized.has(url))return Promise.resolve({status:422,rows:[]})
      const warm=pending.get(url)
      if(!warm)return sharedRead(url,signal)
      // Join the transport as a consumer. A canceled warm owner must not
      // abort a foreground navigation that has promoted the same page.
      const joined=flights.has(url)?sharedRead(url,signal):warm
      const shared=joined.catch(error=>{
        if(signal?.aborted)throw error
        return sharedRead(url,signal)
      })
      if(!signal)return shared
      return new Promise((resolve,reject)=>{
        const abort=()=>reject(signal.reason||new DOMException('Aborted','AbortError'))
        signal.addEventListener('abort',abort,{once:true})
        shared.then(resolve,reject).finally(()=>signal.removeEventListener('abort',abort))
      })
    },
    warm(url,signal){
      if(signal?.aborted)return Promise.reject(signal.reason||new DOMException('Aborted','AbortError'))
      if(pages.has(url))return Promise.resolve({status:200,rows:pages.get(url)})
      if(oversized.has(url))return Promise.resolve(null)
      if(pending.has(url))return pending.get(url)
      if(pending.size>=maxWarm)return Promise.resolve(null)
      const task=sharedRead(url,signal,true).then(result=>{
        const {status,rows}=result
        if(status===422||!Array.isArray(rows)||rows.some(row=>row.length>4096))return null
        pages.set(url,rows)
        return result
      }).finally(()=>pending.delete(url))
      pending.set(url,task)
      return task
    }
  }
}

// Long-line previews carry truncation metadata as well as text. Share their
// requests across panes without dropping that metadata on a cache hit.
export function createSourcePreviewLoader(fetchPreview,{maxBytes=8*1024*1024,maxPages=32}={}){
  const entries=new Map()
  let bytes=0
  const flights=createSourceRowLoader({has:()=>false},fetchPreview)
  return {
    async read(url,signal){
      if(signal?.aborted)throw signal.reason||new DOMException('Aborted','AbortError')
      const hit=entries.get(url)
      if(hit){entries.delete(url);entries.set(url,hit);return hit.value}
      const value=await flights.read(url,signal)
      if(signal?.aborted)throw signal.reason||new DOMException('Aborted','AbortError')
      if(!entries.has(url)&&Array.isArray(value?.rows)&&Array.isArray(value?.truncated)){
        const size=2*url.length+value.rows.reduce((n,row)=>n+16+2*row.length,0)+8*value.truncated.length
        if(size<=maxBytes&&maxPages>0){
          while(entries.size&&(entries.size>=maxPages||bytes+size>maxBytes)){
            const key=entries.keys().next().value
            bytes-=entries.get(key).size;entries.delete(key)
          }
          entries.set(url,{value,size});bytes+=size
        }
      }
      return value
    }
  }
}

// Move within the currently rendered source window. Page controls remain
// available for moving to other windows.
export function mappedFocusIndex(index,count,key){
  if(!count)return -1
  if(key==='Home')return 0
  if(key==='End')return count-1
  if(key==='ArrowDown')return Math.min(count-1,index+1)
  if(key==='ArrowUp')return Math.max(0,index-1)
  return -1
}

// Avoid AltGraph text entry and browser/OS shortcuts without both modifiers.
export function paneFocusShortcut(event,bindings={spec:'Ctrl+Alt+1',right:'Ctrl+Alt+2'}){
  if(event.defaultPrevented||event.isComposing||event.keyCode===229||event.metaKey||!event.ctrlKey||!event.altKey||
    event.shiftKey||event.getModifierState?.('AltGraph'))return null
  const digit=/^Digit([1-4])$/.exec(event.code||'')?.[1]
  const binding=digit?'Ctrl+Alt+'+digit:null
  return binding&&bindings.spec===binding?'spec':binding&&bindings.right===binding?'right':null
}

export function focusSourcePane(pane){
  if(!pane)return false
  const target=pane.querySelector('[data-hit].selected')||
    pane.querySelector('[data-hit][tabindex="0"]')||pane
  if(target===pane&&pane.tabIndex<0)pane.tabIndex=0
  target.focus()
  return true
}

const mappedStops=new WeakMap()
const mappedRowLists=new WeakMap()
export function mappedRows(pane){
  let entry=mappedRowLists.get(pane)
  if(!entry||entry.first!==pane.firstElementChild||entry.count!==pane.childElementCount){
    const rows=[...pane.querySelectorAll('[data-hit]')]
    entry={first:pane.firstElementChild,count:pane.childElementCount,rows,
      indices:new Map(rows.map((row,index)=>[row,index]))}
    mappedRowLists.set(pane,entry)
  }
  return entry.rows
}
export function mappedRowIndex(pane,row){
  mappedRows(pane)
  return mappedRowLists.get(pane).indices.get(row)??-1
}
export function invalidateMappedRows(pane){mappedRowLists.delete(pane)}
export function syncMappedTabStop(pane,preferredLine){
  const cached=mappedStops.get(pane)
  if(preferredLine===undefined&&cached&&pane.contains?.(cached)){
    const focused=document.activeElement
    if(focused!==cached&&focused?.matches?.('[data-hit]')&&pane.contains(focused)){
      cached.tabIndex=-1
      focused.tabIndex=0
      mappedStops.set(pane,focused)
    }
    return
  }
  const rows=mappedRows(pane)
  const active=rows.find(row=>row===document.activeElement)
  const stop=active||rows.find(row=>row.dataset.line===preferredLine)||
    rows.find(row=>row.tabIndex===0)||rows[0]
  for(const row of rows)if(row.tabIndex!==(row===stop?0:-1))row.tabIndex=row===stop?0:-1
  if(stop)mappedStops.set(pane,stop)
  else mappedStops.delete(pane)
}
// Preserve the latest user scroll when an asynchronous source refresh finishes.
export function latestSourceScroll(saved,pane,previousNode){
  return saved&&previousNode&&pane.contains(previousNode)?[pane.scrollLeft,pane.scrollTop]:saved
}
// Read ordered source pages with bounded concurrency. A canceled view must
// never enqueue more requests as earlier pages finish.
export async function readSourcePages(first,last,size,limit,signal,read){
  if(!Number.isSafeInteger(first)||!Number.isSafeInteger(last)||!Number.isSafeInteger(size)||
     !Number.isSafeInteger(limit)||first<1||size<1||limit<1)throw RangeError('Invalid source page range')
  const count=Math.max(0,Math.ceil((last-first+1)/size)), pages=new Array(count)
  let next=0,failed=false
  async function worker(){
    while(!failed){
      signal?.throwIfAborted()
      const index=next++
      if(index>=count)return
      const start=first+index*size
      try{pages[index]=await read(start,Math.min(last,start+size-1))}
      catch(error){failed=true;throw error}
    }
  }
  await Promise.all(Array.from({length:Math.min(limit,count)},worker))
  signal?.throwIfAborted()
  return pages
}
