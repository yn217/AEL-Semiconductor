const ROLE_LABELS=Object.freeze({condition:'条件',acceptance:'受付',datapath:'データ経路',
  state_update:'状態更新',storage:'記憶',output:'出力',priority:'優先順位',timing:'タイミング',
  reset:'リセット',exception:'例外',configuration:'設定',inhibition:'禁止条件'})
// Preserve the stored role alongside its label so the trace remains auditable.
export function traceRoleLabel(role){
  if(typeof role!=='string'||!role.trim())return '未登録'
  return Object.hasOwn(ROLE_LABELS,role)?ROLE_LABELS[role]+' ('+role+')':role
}

export function setupTraceDock({loadPage,loadSources,loadEvidence,jump,review,openOwner,getRelated=()=>[],onRelated=()=>{}}){
  const dock=document.getElementById('trace-dock'), body=dock.querySelector('[data-trace-body]')
  const tbody=dock.querySelector('tbody'), detail=dock.querySelector('[data-trace-detail]')
  const filter=dock.querySelector('[data-trace-filter]'), prev=dock.querySelector('[data-trace-prev]')
  const search=dock.querySelector('[data-trace-search]'), clear=dock.querySelector('[data-trace-clear]')
  let query='',role=''
  const roleLabel=document.createElement('label'),roleInput=document.createElement('input')
  roleLabel.append('役割（完全一致） ',roleInput)
  roleInput.maxLength=64;roleInput.placeholder='例: state_update'
  search.append(roleLabel)
  const next=dock.querySelector('[data-trace-next]'), toggle=dock.querySelector('[data-trace-toggle]')
  const rangeForm=dock.querySelector('[data-trace-range]'), position=dock.querySelector('[data-range-index]')
  const back=dock.querySelector('[data-range-prev]'),forward=dock.querySelector('[data-range-next]')
  const open=dock.querySelector('[data-range-open]'), rangeStatus=dock.querySelector('[data-range-status]')
  const rangeTotal=dock.querySelector('[data-range-total]')
  const pageSize=100
  const tabs=[...dock.querySelectorAll('[role="tab"]')]
  const panels=tabs.map(tab=>document.getElementById(tab.getAttribute('aria-controls')))
  const target=dock.querySelector('[data-dock-target]'), observation=dock.querySelector('[data-dock-observation]')
  const state=dock.querySelector('[data-dock-state]')
  let active=0, evidence=null, evidenceKey=null, evidenceRequest=null
  function syncEvidence(){
    const visible=!body.hidden&&active===1
    const key=visible&&evidence?[evidence.owner,evidence.pattern,evidence.checkpoint].join('/'):null
    if(visible){
      target.textContent=evidence?key.replaceAll('/',' · '):'検証パタン確認でチェックポイントを選択してください。'
      observation.textContent=evidence?.observation||''
    }
    if(key===evidenceKey)return
    evidenceKey=key
    evidenceRequest?.abort();evidenceRequest=null
    state.textContent=''
    if(!key)return
    const {pattern,checkpoint}=evidence
    const request=evidenceRequest=new AbortController()
    const live=()=>!request.signal.aborted&&evidenceRequest===request
    state.textContent='実行証跡を取得中…'
    loadEvidence(pattern,checkpoint,request.signal).then(result=>{
      if(live())state.textContent='実行証跡 · '+result
    }).catch(error=>{if(live())state.textContent=error.message})
  }
  function changeTab(index,focus=false){
    if(index!==active){
      active=index
      for(const [i,tab] of tabs.entries()){
        tab.setAttribute('aria-selected',String(i===index))
        tab.tabIndex=i===index?0:-1
        panels[i].hidden=i!==index
      }
      if(active===0&&needsPage)page(resumeOffset)
      else if(active===0)resumeSources?.()
      if(active!==0)cancelSources()
      if(active!==0&&controller){controller.abort();controller=null;needsPage=true}
      syncEvidence()
    }
    if(focus)tabs[index].focus()
  }
  for(const [i,tab] of tabs.entries()){
    tab.onclick=()=>changeTab(i)
    tab.onkeydown=event=>{
      const next=({ArrowLeft:1-i,ArrowRight:1-i,Home:0,End:1})[event.key]
      if(next===undefined)return
      event.preventDefault();changeTab(next,true)
    }
  }
  const label={approved:'承認済み',proposed:'候補',reproposed:'再候補',deferred:'保留',stale:'失効',rejected:'却下',invalid:'無効'}
  // Counts cover the complete matching result, including rows outside the current page.
  const statusLinks=document.createElement('div')
  statusLinks.className='trace-status-links'
  statusLinks.setAttribute('role','group')
  statusLinks.setAttribute('aria-label','関連付けの状態別件数と一覧')
  dock.querySelector('[data-trace-count]').closest('.trace-toolbar').append(statusLinks)
  const roleLinks=document.createElement('div')
  roleLinks.className='trace-status-links'
  roleLinks.setAttribute('role','group');roleLinks.setAttribute('aria-label','役割別件数と一覧')
  statusLinks.after(roleLinks)
  function showRoleLinks(counts){
    roleLinks.replaceChildren()
    if(role){
      const reset=document.createElement('button');reset.type='button';reset.textContent='全役割に戻す · '+role
      reset.onclick=()=>{role='';roleInput.value='';page(0)};roleLinks.append(reset);return
    }
    const values=counts?.[filter.value]||{}
    for(const [name,count] of Object.entries(values).sort(([a],[b])=>a.localeCompare(b))){
      const item=document.createElement(name?'button':'span')
      item.textContent=(name?traceRoleLabel(name):'役割未登録')+' '+count
      if(name){item.type='button';item.onclick=()=>{role=name;roleInput.value=name;page(0)}}
      roleLinks.append(item)
    }
  }
  const selectionTools=document.createElement('div')
  selectionTools.className='trace-selection-tools'
  selectionTools.setAttribute('role','group')
  selectionTools.setAttribute('aria-label','関連付けの複数選択')
  const selectPage=document.createElement('button'),clearSelection=document.createElement('button')
  const selectionCount=document.createElement('span')
  selectPage.type=clearSelection.type='button'
  selectPage.textContent='表示ページを追加';clearSelection.textContent='選択解除'
  selectionCount.setAttribute('role','status')
  selectionTools.append(selectionCount,selectPage,clearSelection)
  statusLinks.before(selectionTools)
  let checks=new Map()
  function updateSelection(){
    const selectedIds=new Set(owner?getRelated(owner.id):[])
    for(const [check,id] of checks){
      check.checked=selectedIds.has(id)
      check.disabled=!check.checked&&selectedIds.size>=256
    }
    selectionCount.textContent='選択 '+selectedIds.size+' / 256'
    clearSelection.disabled=!selectedIds.size
    selectPage.disabled=!items.some(item=>!selectedIds.has(item.trace.id))||selectedIds.size>=256
  }
  function changeSelection(ids){
    if(!owner)return
    onRelated(owner.id,ids)
    updateSelection()
  }
  selectPage.onclick=()=>{
    const ids=new Set(owner?getRelated(owner.id):[])
    for(const item of items){if(ids.size>=256)break;ids.add(item.trace.id)}
    changeSelection([...ids])
  }
  clearSelection.onclick=()=>changeSelection([])
  window.addEventListener('sael:selection-context',updateSelection)
  const statusButtons=new Map()
  for(const [key,name] of Object.entries(label)){
    const button=document.createElement('button')
    button.type='button';button.textContent=name
    button.onclick=()=>{filter.value=filter.value===key?'all':key;page(0)}
    statusLinks.append(button);statusButtons.set(key,button)
  }
  let owner=null, offset=0, total=0, controller=null, selected=null, items=[], rowButtons=[], needsPage=true, counts=null, countsQuery=null,rangeCounts=null
  let resumeOffset=0,sourceRequest=null,resumeSources=null,sourceTicket=0
  const sourceCache=new Map(),pageCache=new Map()
  let pageCacheWeight=0,pageCacheRevision=0
  function clearPageCache(){pageCache.clear();pageCacheWeight=0;pageCacheRevision++}
  // A review can change the visible state. Discard cached pages before opening it.
  document.addEventListener('sael:review-trace',clearPageCache)
  function cachedPage(key){
    const entry=pageCache.get(key)
    if(!entry)return null
    pageCache.delete(key);pageCache.set(key,entry)
    return entry.value
  }
  function rememberPage(key,value){
    // Count text as well as rows so unusually long reasons cannot fill the cache.
    const weight=256+value.items.reduce((n,item)=>n+256+
      (item.trace?.rationale?.length||0)*2+(item.artifact?.path?.length||0)*2,0)
    if(weight>2*1024*1024)return
    const previous=pageCache.get(key)
    if(previous){pageCacheWeight-=previous.weight;pageCache.delete(key)}
    pageCache.set(key,{value,weight});pageCacheWeight+=weight
    while(pageCache.size>16||pageCacheWeight>2*1024*1024){
      const oldest=pageCache.keys().next().value
      pageCacheWeight-=pageCache.get(oldest).weight;pageCache.delete(oldest)
    }
  }
  function cancelSources(){
    sourceTicket++
    sourceRequest?.controller.abort()
    sourceRequest=null
  }
  function sourceWindow(id,start){
    const key=JSON.stringify([id,start])
    if(sourceRequest?.key===key)return sourceRequest.promise
    sourceRequest?.controller.abort()
    sourceRequest=null
    if(sourceCache.has(key))return sourceCache.get(key)
    const request={key,controller:new AbortController()}
    sourceRequest=request
    request.promise=Promise.resolve(loadSources(id,start,request.controller.signal)).then(result=>{
      if(!request.controller.signal.aborted){
        sourceCache.set(key,result)
        if(sourceCache.size>4)sourceCache.delete(sourceCache.keys().next().value)
      }
      return result
    }).finally(()=>{if(sourceRequest===request)sourceRequest=null})
    return request.promise
  }
  function positionControls(){
    const index=selected===null?null:offset+selected
    const empty=!items.length
    position.disabled=open.disabled=empty
    position.max=String(total)
    position.placeholder=empty?'':String(offset+1)
    position.value=index===null?'':String(index+1)
    rangeTotal.textContent='/ '+total
    const ranges=rangeCounts?.[filter.value]
    if(ranges)rangeTotal.textContent+=' · 有効 '+ranges.resolved+' / 未解決 '+ranges.unresolved
    back.disabled=empty||(index??offset)===0
    forward.disabled=empty||(index!==null&&index+1>=total)
    rangeStatus.textContent=''
  }
  function reveal(index){
    const item=items[index]
    if(!item)return
    inspect(item,index)
    const button=rowButtons[index]
    position.value=String(offset+index+1)
    button.scrollIntoView?.({block:'nearest',inline:'nearest'})
    if(!item.anchor?.valid||!item.anchor.snapshot?.span){
      rangeStatus.textContent='未解決 · 原文への移動を停止'
      return
    }
    // Keep the selected parent and its filtered list when stepping through inherited ranges.
    rangeStatus.textContent=(item.artifact?.path||item.anchor.artifact)+' · L'+item.anchor.snapshot.span.startLine
    jump(item.anchor,{id:owner.id})
  }
  function moveTo(ordinal){
    if(!Number.isSafeInteger(ordinal)||ordinal<0||ordinal>=total||!items.length)return
    if(ordinal>=offset&&ordinal<offset+items.length)reveal(ordinal-offset)
    else return page(Math.floor(ordinal/pageSize)*pageSize,ordinal)
  }
  back.onclick=()=>moveTo(offset+(selected??0)-1)
  forward.onclick=()=>moveTo(offset+(selected??-1)+1)
  rangeForm.onsubmit=e=>{e.preventDefault();moveTo(position.valueAsNumber-1)}
  const node=(tag,text)=>{const n=document.createElement(tag);n.textContent=text;return n}
  function inspect(item,index){
    // Re-selecting the current row should retain its detail and pending source
    // request. Only the two affected buttons need accessibility updates.
    if(selected===index)return
    if(selected!==null)rowButtons[selected]?.setAttribute('aria-pressed','false')
    rowButtons[index]?.setAttribute('aria-pressed','true')
    selected=index
    positionControls()
    detail.closest('.trace-inspector').scrollTop=0
    detail.replaceChildren(node('strong',item.trace.id+' · '+(label[item.trace.reviewState]||item.trace.reviewState)))
    const span=item.anchor?.snapshot?.span
    const target=node('button','対応範囲 · '+(item.artifact?.path||item.anchor?.artifact||'未登録')+
      (span?' · L'+span.startLine+':'+span.startColumn+'–'+span.endLine+':'+span.endColumn:''))
    target.disabled=!item.anchor?.valid||!span
    target.onclick=()=>jump(item.anchor,{id:item.owner})
    detail.append(target,node('p','役割 · '+traceRoleLabel(item.ref.role)),
      node('p','関連付け理由 · '+(item.trace.rationale?.trim()||'未登録')))
    if(item.owner&&item.owner!==owner?.id){
      const inherited=node('button','元の要求を開く · '+item.owner)
      inherited.disabled=!openOwner
      inherited.onclick=()=>openOwner?.(item.owner)
      detail.append(node('p','下位要求からの関連付け · '+item.owner),inherited)
    }else detail.append(node('p','選択要求の直接関連 · '+(item.owner||'未登録')))
    const metadata=node('details','')
    metadata.append(node('summary','関連付けの情報'),
      node('p',(item.trace.from?.id||item.owner)+' → '+(item.trace.to?.id||'未登録')+
        ' · '+(item.trace.relation||'関係種別未登録')+' · '+traceRoleLabel(item.ref.role)),
      node('p','rev '+(item.trace.revision??'未記録')+' · '+(item.trace.origin||'起点未記録')+
        ' · '+(item.trace.scope?.join(', ')||'適用範囲未記録')))
    detail.append(metadata)
    const button=node('button','関連付けをレビュー')
    button.onclick=()=>review(item.trace.id);detail.append(button)
    const sources=node('section',''), heading=node('strong','要求の仕様範囲')
    sources.append(heading);detail.append(sources)
    async function sourcePage(start){
      const ticket=++sourceTicket
      resumeSources=()=>sourcePage(start)
      sources.replaceChildren(heading,node('p','仕様範囲を取得中…'))
      try{
        const result=await sourceWindow(item.owner,start)
        if(ticket!==sourceTicket)return
        resumeSources=null
        sources.replaceChildren(heading)
        if(!result.total)sources.append(node('p','仕様範囲は未登録です。'))
        for(const ref of result.items){
          const span=ref.anchor?.snapshot?.span
          const file=ref.artifactPath||ref.anchor?.artifact
          const location=span?'L'+span.startLine+':'+span.startColumn+'–'+span.endLine+':'+span.endColumn:''
          const go=node('button',[ref.id,file,ref.anchor?.valid?location:'未解決'].filter(Boolean).join(' · '))
          go.disabled=!ref.anchor?.valid||!span
          go.onclick=()=>jump(ref.anchor,{id:item.owner})
          sources.append(go)
        }
        const prev=node('button','仕様範囲の前へ'), next=node('button','仕様範囲の次へ')
        prev.disabled=start===0;next.disabled=start+result.items.length>=result.total
        prev.onclick=()=>sourcePage(Math.max(0,start-100));next.onclick=()=>sourcePage(start+result.items.length)
        sources.append(prev,node('span',result.total?start+1+'–'+(start+result.items.length)+' / '+result.total:'0'),next)
      }catch(error){
        if(ticket===sourceTicket){
          resumeSources=null
          const retry=node('button','仕様範囲を再取得');retry.onclick=()=>sourcePage(start)
          sources.replaceChildren(heading,node('p',error.message),retry)
        }
      }
    }
    sourcePage(0)
  }
  function renderRows(){
    tbody.replaceChildren()
    rowButtons=[];checks=new Map()
    for(const [index,item] of items.entries()){
      const tr=node('tr',''), name=node('td',''), select=node('button',item.trace.id)
      select.setAttribute('aria-pressed',String(index===selected))
      rowButtons.push(select)
      const check=document.createElement('input')
      check.type='checkbox';check.setAttribute('aria-label',item.trace.id+' を複数選択')
      checks.set(check,item.trace.id)
      check.onchange=()=>{
        const ids=new Set(owner?getRelated(owner.id):[])
        if(check.checked&&ids.size<256)ids.add(item.trace.id)
        else if(!check.checked)ids.delete(item.trace.id)
        changeSelection([...ids])
      }
      name.append(check)
      select.onclick=()=>inspect(item,index);name.append(select)
      select.onkeydown=e=>{
        if(e.isComposing||e.ctrlKey||e.altKey||e.metaKey||e.shiftKey)return
        const delta=e.key==='ArrowDown'?1:e.key==='ArrowUp'?-1:0
        if(!delta)return
        e.preventDefault()
        const ordinal=offset+index+delta
        if(ordinal<0||ordinal>=total)return
        if(rowButtons[index+delta]){
          inspect(items[index+delta],index+delta);rowButtons[index+delta].focus()
        }else page(Math.floor(ordinal/pageSize)*pageSize,ordinal,true)
      }
      if(item.owner&&item.owner!==owner?.id)name.append(node('small','下位要求 · '+item.owner))
      const span=item.anchor?.valid&&item.anchor.snapshot?.span
      const loc=node('td',''), go=node('button',span?'L'+span.startLine:'未解決')
      go.disabled=!span
      go.onclick=()=>{inspect(item,index);jump(item.anchor,{id:item.owner})};loc.append(go)
      if(item.artifact?.path){
        const file=node('small',item.artifact.path.split(/[\\/]/).pop())
        file.title=item.artifact.path;loc.append(file)
      }
      const reason=node('td',item.trace.rationale?.trim()||'未登録')
      reason.className='trace-reason-cell'
      reason.title=reason.textContent
      tr.append(name,loc,node('td',traceRoleLabel(item.ref.role)),reason,node('td',label[item.trace.reviewState]||item.trace.reviewState))
      tbody.append(tr)
    }
    if(!items.length){const tr=node('tr',''), td=node('td','該当する関連付けはありません。')
      td.colSpan=5;tr.append(td);tbody.append(tr)}
    const count=dock.querySelector('[data-trace-count]')
    count.title=count.textContent=(owner?.id||'')+' · '+total+' 項目'+
      (counts?' · '+Object.entries(label).map(([key,name])=>name+' '+(counts[key]??0)).join(' / '):'')
    statusLinks.hidden=!counts
    for(const [key,button] of statusButtons){
      button.textContent=label[key]+' '+(counts?.[key]??0)
      button.disabled=!counts?.[key]&&filter.value!==key
      button.setAttribute('aria-pressed',String(filter.value===key))
    }
    dock.querySelector('[data-trace-page]').textContent=total?(offset+1)+'–'+Math.min(offset+pageSize,total)+' / '+total:'0'
    prev.disabled=offset===0;next.disabled=offset+pageSize>=total
    positionControls();updateSelection()
  }
  async function page(start,ordinal=null,focusOnly=false){
    if(!owner||start<0||body.hidden||active!==0)return
    const trigger=document.activeElement
    const retain=ordinal!==null&&rangeForm.contains?.(trigger)
    cancelSources();resumeSources=null;resumeOffset=start
    needsPage=false
    controller?.abort();controller=new AbortController()
    const signal=controller.signal
    // Filtering changes the page, while the counts still cover the same query.
    // Keep the status controls mounted and focused until the response arrives.
    const countKey=JSON.stringify([owner.id,query,role])
    if(countsQuery!==countKey){counts=null;countsQuery=null;rangeCounts=null}
    items=[];selected=null;renderRows()
    detail.textContent='関連付けを取得中…'
    prev.disabled=true;next.disabled=true
    try{
      const cacheKey=JSON.stringify([owner.id,start,filter.value,query,role])
      let result=cachedPage(cacheKey)
      if(!result){
        const revision=pageCacheRevision
        result=await loadPage(owner.id,start,filter.value,signal,query,role)
        if(signal.aborted)return
        if(revision===pageCacheRevision)rememberPage(cacheKey,result)
      }
      if(signal.aborted)return
      offset=start;total=result.total;items=result.items;counts=result.counts||null;rangeCounts=result.rangeCounts||null;countsQuery=countKey;selected=null
      showRoleLinks(result.roleCounts)
      detail.textContent='関連付けを選択してください。';renderRows()
      if(ordinal!==null&&items[ordinal-start]){
        const index=ordinal-start
        if(focusOnly){inspect(items[index],index);rowButtons[index].focus()}
        else{
          reveal(index)
          if(retain&&document.activeElement===document.body)
            (trigger.disabled?position:trigger).focus({preventScroll:true})
        }
      }
    }catch(error){
      if(!signal.aborted){
        const retry=node('button','関連付けを再取得');retry.onclick=()=>page(start,ordinal,focusOnly)
        detail.replaceChildren(node('p',error.message),retry)
      }
    }
    finally{if(controller?.signal===signal)controller=null}
  }
  filter.onchange=()=>page(0)
  search.onsubmit=event=>{
    event.preventDefault()
    query=search.elements.q.value.trim()
    role=roleInput.value.trim()
    page(0)
  }
  clear.onclick=()=>{search.elements.q.value='';roleInput.value='';query='';role='';page(0)}
  prev.onclick=()=>page(offset-pageSize);next.onclick=()=>page(offset+pageSize)
  toggle.onclick=()=>{
    body.hidden=!body.hidden;toggle.setAttribute('aria-expanded',String(!body.hidden))
    toggle.textContent=body.hidden?'確認ドックを開く':'確認ドックを閉じる'
    if(body.hidden){cancelSources()}
    if(body.hidden&&controller){controller.abort();controller=null;needsPage=true}
    else if(!body.hidden&&active===0&&needsPage)page(resumeOffset)
    else if(!body.hidden&&active===0)resumeSources?.()
    syncEvidence()
  }
  return (requirement,target)=>{
    evidence=target
    syncEvidence()
    if(owner?.id===requirement?.id)return
    cancelSources();resumeSources=null;sourceCache.clear();resumeOffset=0
    controller?.abort();controller=null
    owner=requirement;offset=0;total=0;items=[];selected=null;counts=null;countsQuery=null;needsPage=true
    detail.textContent='関連付けを選択してください。';renderRows()
    if(!body.hidden&&active===0)page(0)
  }
}
