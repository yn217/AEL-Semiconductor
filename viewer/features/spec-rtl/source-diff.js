import {request as coreRequest} from '../../services/connection.mjs'
import {checkImpactPage,createRetestDraftPanel} from './impact-retest-draft.mjs'

// Record comparisons must belong to the requested snapshot, target and page.
export function checkRecordDiffPage(result,snapshotId,kind,id,revision,start){
  const data=result?.data
  const commit=/^(?:[a-f0-9]{40}|[a-f0-9]{64})$/
  if(result?.snapshotId!==snapshotId||data?.snapshotId!==snapshotId||!data||
    !['pattern','trace'].includes(kind)||data[kind+'Id']!==id||data.start!==start||
    typeof data.commit!=='string'||!commit.test(data.commit)||
    (commit.test(revision)&&data.commit!==revision)||!Array.isArray(data.changes))
    throw Error('比較の版・対象・表示位置が一致しません。比較を開き直してください。')
  return data
}

export function setupSourceDiff(snapshot,worker,openImpactCheckpoint=()=>{},lookupRecord=()=>null){
  const files=snapshot.records.filter(r=>r.kind==='Artifact'&&r.hash&&r.path)
  const filesById=new Map(files.map(f=>[f.id,f]))
  let tracesByRequirement=null
  function requirementTraces(id){
    if(!tracesByRequirement){
      tracesByRequirement=new Map()
      const requirements=new Set(snapshot.records.filter(r=>r.kind==='Requirement').map(r=>r.id))
      for(const trace of snapshot.records){
        if(trace.kind!=='Trace')continue
        for(const ref of new Set([trace.from?.id,trace.to?.id])){
          if(!requirements.has(ref))continue
          if(!tracesByRequirement.has(ref))tracesByRequirement.set(ref,[])
          tracesByRequirement.get(ref).push(trace)
        }
      }
    }
    return tracesByRequirement.get(id)||[]
  }
  const dialog=document.createElement('dialog')
  dialog.id='source-diff-dialog'
  dialog.setAttribute('aria-label','Git版と登録原文の比較')
  dialog.innerHTML=`
    <header><strong>原文の版比較</strong><button data-close>閉じる</button></header>
    <form data-form>
      <label>ファイル検索 <input data-search type="search" placeholder="path または ID"></label>
      <label>登録原文 <select data-file></select></label>
      <button type="button" data-file-prev disabled>原文一覧の前へ</button>
      <span data-file-count aria-live="polite"></span>
      <button type="button" data-file-next disabled>原文一覧の次へ</button>
      <label>Git 版 <input data-revision value="HEAD" required maxlength="128"></label>
      <button>比較する</button>
      <button type="button" data-structure>RTL 構文を比較</button>
      <button type="button" data-sections>仕様 ID を比較</button>
      <button type="button" data-impact>直前 snapshot の変更影響</button>
      <button type="button" data-retest>再検証範囲をプレビュー</button>
    </form>
    <form data-pattern-form>
      <label>検証パタン ID <input data-pattern required placeholder="VP-FIFO-001-01"></label>
      <button>パタン項目を比較</button>
    </form>
    <form data-trace-form>
      <label>関連付け ID <input data-trace required placeholder="TR-FIFO-003-A"></label>
      <label>旧版パス（改名・削除時） <input data-trace-path placeholder=".sael/traces/ID.json" maxlength="1024"></label>
      <button>関連付けを比較</button>
    </form>
    <p data-status role="status">Git のコミットと現在の登録原文を比較します。</p>
    <div data-columns class="diff-columns"><strong>Git 版</strong><strong>登録原文</strong></div>
    <div data-rows class="diff-rows"></div>
    <nav><button data-prev disabled>前へ</button><button data-next disabled>次へ</button>
      <button data-prev-change disabled>前の変更へ</button><button data-next-change disabled>次の変更へ</button></nav>`
  document.body.append(dialog)
  const el=name=>dialog.querySelector('[data-'+name+']')
  const retestDraft=createRetestDraftPanel({snapshot,request:coreRequest})
  el('columns').before(retestDraft.root)
  const columnsDialog=document.createElement('dialog')
  columnsDialog.id='source-diff-columns-dialog'
  columnsDialog.setAttribute('aria-label','長い行の原文')
  columnsDialog.innerHTML=`<header><strong>長い行の原文</strong><button data-close>閉じる</button></header>
    <form data-jump><label>開始列 <input data-column type="number" min="1" max="9999999999" step="1" required></label>
      <button>列へ移動</button></form>
    <p data-status role="status"></p><pre data-text></pre>
    <nav><button data-prev>前の列</button><button data-next>次の列</button>
      <button data-retry hidden>再取得</button></nav>`
  document.body.append(columnsDialog)
  const columnPart=name=>columnsDialog.querySelector('[data-'+name+']')
  let columnRequest=null, columnContext=null, columnHistory=[], currentColumn=null, followingColumn=null
  function rememberColumn(){
    columnHistory.push(currentColumn)
    if(columnHistory.length>128)columnHistory.shift()
  }
  async function readColumns(column,direction='replace'){
    columnRequest?.abort();columnRequest=new AbortController()
    const signal=columnRequest.signal, context=columnContext
    columnPart('prev').disabled=columnPart('next').disabled=true
    columnPart('status').textContent='取得中…'
    columnPart('retry').hidden=true
    try{
      const params=new URLSearchParams({snapshot:snapshot.snapshotId,...context,column:String(column)})
      const response=await fetch('/api/v1/source-diff-columns?'+params,{
        headers:{'X-SAEL-Session':snapshot.session||''},signal})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'原文を取得できません。')
      if(signal.aborted||!columnsDialog.open)return
      const data=result.data
      if(result.snapshotId!==snapshot.snapshotId||data.commit!==context.revision||
        data.side!==context.side||String(data.line)!==context.line||data.column!==column)
        throw Error('原文の版または表示位置が一致しません。比較を開き直してください。')
      if(direction==='forward'&&currentColumn!==null)rememberColumn()
      if(direction==='back')columnHistory.pop()
      currentColumn=column
      followingColumn=data.next
      columnPart('column').value=String(column)
      columnPart('next').textContent='次の列'
      columnPart('text').textContent=data.text
      columnPart('status').textContent=(context.side==='old'?'Git 版':'登録原文')+' · L'+context.line+
        ' · 列 '+column+' から · '+data.commit.slice(0,12)
      columnPart('prev').disabled=!columnHistory.length
      columnPart('next').disabled=data.next===null
      columnPart('next').onclick=()=>{if(followingColumn!==null)readColumns(followingColumn,'forward')}
      columnPart('prev').onclick=()=>{if(columnHistory.length)readColumns(columnHistory.at(-1),'back')}
    }catch(error){
      if(!signal.aborted){
        columnPart('status').textContent=error.message+(currentColumn===null?'':' · 表示中の列 '+currentColumn+' を保持')
        columnPart('prev').disabled=!columnHistory.length
        columnPart('next').disabled=followingColumn===null
        columnPart('retry').hidden=false
        columnPart('retry').onclick=()=>readColumns(column,direction)
      }
    }
  }
  function showColumns(side,line,revision,file){
    columnContext={side,line:String(line),revision,artifact:file};columnHistory=[]
    currentColumn=followingColumn=null
    columnPart('column').value='1';columnPart('text').textContent=''
    columnPart('next').textContent='次の列'
    columnsDialog.showModal();readColumns(1)
  }
  columnPart('jump').onsubmit=event=>{
    event.preventDefault()
    const column=Number(columnPart('column').value)
    if(!Number.isSafeInteger(column)||column<1||column>9999999999||column===currentColumn)return
    readColumns(column,'forward')
  }
  function cancelColumns(){columnRequest?.abort();columnContext=null}
  columnPart('close').onclick=()=>{cancelColumns();columnsDialog.close()}
  columnsDialog.onclose=()=>{if(!columnsDialog.open)cancelColumns()}
  const select=el('file'), search=el('search')
  let first=1, next=null, pinned=null, artifact=null, request=null, ticket=0, mode='source'
  let previousChange=null, nextChange=null
  function setMode(value){
    mode=value
    dialog.dataset.diffMode=value
    if(value!=='retest')retestDraft.hide()
    for(const name of ['prev-change','next-change']){
      el(name).hidden=value!=='source'
      el(name).disabled=true
    }
    previousChange=nextChange=null
  }
  let searchTicket=0,searchTimer=0,fileOffset=0
  function options(matches){
    const previous=select.value
    select.replaceChildren(...matches.map(f=>new Option(f.path+' · '+f.id,f.id)))
    if(matches.some(f=>f.id===previous))select.value=previous
  }
  options(files.slice(0,100))
  function pageControls(total){
    el('file-count').textContent=total?`${fileOffset+1}–${Math.min(fileOffset+100,total)} / ${total}`:'0 件'
    el('file-prev').disabled=fileOffset===0
    el('file-next').disabled=fileOffset+100>=total
  }
  pageControls(files.length)
  function cancelSearch(){
    clearTimeout(searchTimer);searchTicket++
    worker.postMessage({type:'file-search-cancel',side:'diff'})
  }
  search.oninput=()=>{
    cancelSearch()
    fileOffset=0;el('file-prev').disabled=el('file-next').disabled=true
    const ticket=searchTicket
    select.disabled=true
    searchTimer=setTimeout(()=>worker.postMessage({type:'file-search',side:'diff',ticket,term:search.value,offset:0}),120)
  }
  function filePage(offset){
    cancelSearch();fileOffset=offset;select.disabled=true
    el('file-prev').disabled=el('file-next').disabled=true
    worker.postMessage({type:'file-search',side:'diff',ticket:searchTicket,term:search.value,offset})
  }
  el('file-prev').onclick=()=>filePage(Math.max(0,fileOffset-100))
  el('file-next').onclick=()=>filePage(fileOffset+100)
  worker.addEventListener('message',({data})=>{
    if(data?.type!=='file-search'||data.side!=='diff'||data.ticket!==searchTicket)return
    if(data.error){select.disabled=false;pageControls(0);el('status').textContent='ファイル索引を取得できません。再検索してください。';return}
    fileOffset=data.offset||0
    options(data.ids.map(id=>filesById.get(id)).filter(Boolean));select.disabled=false;pageControls(data.total)
  })
  el('close').onclick=()=>dialog.close()
  dialog.onclose=()=>{
    // A close event can arrive after the dialog has already been reopened.
    if(dialog.open)return
    request?.abort();cancelColumns()
    if(columnsDialog.open)columnsDialog.close()
    retestDraft.hide();ticket++;cancelSearch();select.disabled=false
  }
  document.getElementById('diff-open').onclick=()=>dialog.showModal()
  function cell(line,text,kind,truncated=false,openFull=null){
    const node=document.createElement('div')
    node.className='diff-cell '+kind
    const number=document.createElement('span'), content=document.createElement('code')
    number.textContent=line??'';content.textContent=(text??'')+(truncated?' …':'')
    if(kind==='removed'||kind==='added'){
      const marker=document.createElement('small')
      marker.className='diff-change-marker'
      marker.textContent=kind==='removed'?'−':'+'
      marker.setAttribute('aria-label',kind==='removed'?'比較元のみ':'比較先のみ')
      node.append(marker)
    }
    if(truncated)content.title='長い行の先頭4096バイトを表示しています。'
    if(text?.length>60)content.tabIndex=0
    node.append(number,content)
    if(truncated){
      const badge=document.createElement(openFull?'button':'small')
      badge.textContent=openFull?'長行の続きを表示':'長行省略';badge.title=content.title
      if(openFull)badge.onclick=openFull
      node.append(badge)
    }
    return node
  }
  function sourceColumns(){
    el('columns').innerHTML='<strong>Git 版</strong><strong>登録原文</strong>'
  }
  async function compare(line,revision,file){
    sourceColumns()
    setMode('source')
    request?.abort();request=new AbortController()
    const current=++ticket
    el('status').textContent='比較中…'
    el('prev').disabled=el('next').disabled=true
    try{
      const params=new URLSearchParams({snapshot:snapshot.snapshotId,artifact:file,revision,first:String(line)})
      const response=await fetch('/api/v1/source-diff?'+params,{
        headers:{'X-SAEL-Session':snapshot.session||''},signal:request.signal})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'比較できません。Git版と原文を確認してください。')
      if(current!==ticket)return
      const data=result.data
      if(result.snapshotId!==snapshot.snapshotId||!data||data.artifactId!==file||data.first!==line||
        !/^(?:[a-f0-9]{40}|[a-f0-9]{64})$/.test(data.commit)||
        (/^(?:[a-f0-9]{40}|[a-f0-9]{64})$/.test(revision)&&data.commit!==revision))
        throw Error('比較の版または表示位置が一致しません。比較を開き直してください。')
      first=data.first;next=data.next;pinned=data.commit;artifact=file
      previousChange=data.previousChange;nextChange=data.nextChange
      el('prev-change').disabled=previousChange==null;el('next-change').disabled=nextChange==null
      const rows=document.createDocumentFragment()
      for(const row of data.rows){
        rows.append(cell(row.oldLine,row.oldText,row.oldLine===null?'empty':row.kind==='equal'?'equal':'removed',row.oldTruncated,
          ()=>showColumns('old',row.oldLine,data.commit,file)),
          cell(row.newLine,row.newText,row.newLine===null?'empty':row.kind==='equal'?'equal':'added',row.newTruncated,
          ()=>showColumns('new',row.newLine,data.commit,file)))
      }
      el('rows').replaceChildren(rows);el('rows').scrollTop=0
      el('status').textContent=pinned.slice(0,12)+' → '+data.contentHash.slice(0,12)+
        ' · 表示行 '+first+' からの範囲比較'
      el('prev').disabled=first<=1;el('next').disabled=!next
    }catch(error){
      if(current===ticket&&error.name!=='AbortError'){
        el('rows').replaceChildren();el('status').textContent=error.message
      }
    }
  }
  async function comparePattern(offset,revision,id){
    sourceColumns()
    setMode('pattern')
    request?.abort();request=new AbortController()
    const current=++ticket
    el('status').textContent='パタンを比較中…'
    el('prev').disabled=el('next').disabled=true
    try{
      const params=new URLSearchParams({snapshot:snapshot.snapshotId,pattern:id,revision,start:String(offset)})
      const response=await fetch('/api/v1/pattern-diff?'+params,{
        headers:{'X-SAEL-Session':snapshot.session||''},signal:request.signal})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'パタンを比較できません。')
      if(current!==ticket)return
      const data=checkRecordDiffPage(result,snapshot.snapshotId,'pattern',id,revision,offset)
      first=data.start;next=data.next;pinned=data.commit;artifact=id
      const rows=document.createDocumentFragment()
      for(const change of data.changes){
        const value=v=>v===null?'':typeof v==='string'?v:JSON.stringify(v,null,2)
        rows.append(cell(change.path,value(change.old),change.kind==='add'?'empty':'removed'),
          cell(change.path,value(change.new),change.kind==='remove'?'empty':'added'))
      }
      el('rows').replaceChildren(rows);el('rows').scrollTop=0
      el('status').textContent=pinned.slice(0,12)+' → '+id+' · 変更 '+data.total+' 件'
      el('prev').disabled=first===0;el('next').disabled=next===null
    }catch(error){
      if(current===ticket&&error.name!=='AbortError'){
        el('rows').replaceChildren();el('status').textContent=error.message
      }
    }
  }
  el('pattern-form').onsubmit=event=>{
    event.preventDefault()
    comparePattern(0,el('revision').value.trim(),el('pattern').value.trim())
  }
  let traceOldPath=''
  async function compareTrace(offset,revision,id,oldPath=traceOldPath){
    sourceColumns()
    setMode('trace')
    request?.abort();request=new AbortController()
    const current=++ticket
    el('status').textContent='関連付けを比較中…'
    el('prev').disabled=el('next').disabled=true
    try{
      const params=new URLSearchParams({snapshot:snapshot.snapshotId,trace:id,revision,start:String(offset)})
      if(oldPath)params.set('oldPath',oldPath)
      const response=await fetch('/api/v1/trace-diff?'+params,{
        headers:{'X-SAEL-Session':snapshot.session||''},signal:request.signal})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'関連付けを比較できません。')
      if(current!==ticket)return
      const data=checkRecordDiffPage(result,snapshot.snapshotId,'trace',id,revision,offset)
      first=data.start;next=data.next;pinned=data.commit;artifact=id;traceOldPath=oldPath
      const rows=document.createDocumentFragment()
      const candidate=lookupRecord(id)
      const currentTrace=candidate?.kind==='Trace'?candidate:null
      if(currentTrace){
        const context=document.createElement('div')
        context.className='spec-diff-traces'
        context.textContent='現行対象 '+(currentTrace.from?.id||'?')+' → '+(currentTrace.to?.id||'?')+
          ' · '+(currentTrace.reviewState||currentTrace.lifecycle||'状態不明')+' · rev '+(currentTrace.revision??'?')
        rows.append(context)
      }
      for(const change of data.changes){
        const value=v=>v===null?'':typeof v==='string'?v:JSON.stringify(v,null,2)
        rows.append(cell(change.path||id,value(change.old),change.kind==='add'?'empty':'removed'),
          cell(change.path||id,value(change.new),change.kind==='remove'?'empty':'added'))
      }
      el('rows').replaceChildren(rows);el('rows').scrollTop=0
      el('status').textContent=pinned.slice(0,12)+' → '+id+' · 変更 '+data.total+' 件 · '+
        (data.scope==='explicit_path'?'指定した旧版パス':data.scope==='discovered_path'?'旧版パスを検出':'同一パスを比較')+
        (data.comparedPath?' · '+data.comparedPath:'')+
        (data.currentPath&&data.currentPath!==data.comparedPath?' → '+data.currentPath:'')
      el('prev').disabled=first===0;el('next').disabled=next===null
    }catch(error){
      if(current===ticket&&error.name!=='AbortError'){
        el('rows').replaceChildren();el('status').textContent=error.message
      }
    }
  }
  el('trace-form').onsubmit=event=>{
    event.preventDefault()
    compareTrace(0,el('revision').value.trim(),el('trace').value.trim(),el('trace-path').value.trim())
  }
  async function readCancellableDiff(path,params,signal){
    const searchId=crypto.randomUUID().replaceAll('-','')
    params.set('searchId',searchId)
    const cancel=()=>{
      fetch('/api/v1/source-search/cancel',{method:'POST',keepalive:true,
        headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({searchId})}).catch(()=>{})
    }
    signal.addEventListener('abort',cancel,{once:true})
    try{
      if(signal.aborted){cancel();throw new DOMException('Aborted','AbortError')}
      const response=await fetch(path+'?'+params,{headers:{'X-SAEL-Session':snapshot.session||''},signal})
      return {response,result:await response.json()}
    }finally{signal.removeEventListener('abort',cancel)}
  }
  async function compareStructure(offset,revision,id){
    sourceColumns()
    setMode('structure')
    request?.abort();request=new AbortController()
    const current=++ticket
    el('status').textContent='RTL 構文を解析中…'
    el('prev').disabled=el('next').disabled=true
    try{
      const params=new URLSearchParams({snapshot:snapshot.snapshotId,artifact:id,revision,start:String(offset)})
      const {response,result}=await readCancellableDiff('/api/v1/rtl-structure-diff',params,request.signal)
      if(!response.ok)throw Error(result.message||'RTL 構文を比較できません。')
      if(current!==ticket)return
      const data=result.data
      first=data.start;next=data.next;pinned=data.commit;artifact=id
      const rows=document.createDocumentFragment()
      for(const change of data.changes){
        const describe=nodes=>nodes.map(n=>'L'+n.span.startLine+':'+n.span.startColumn+
          '–'+n.span.endLine+':'+n.span.endColumn+' · '+n.fingerprint.slice(0,12)).join('\n')
        const label=change.symbol+' · '+change.nodeKind+' · '+change.kind
        rows.append(cell(label,describe(change.old),change.kind==='add'?'empty':'removed'),
          cell(label,describe(change.new),change.kind==='remove'?'empty':'added'))
      }
      el('rows').replaceChildren(rows);el('rows').scrollTop=0
      el('status').textContent=pinned.slice(0,12)+' · 構文変更候補 '+data.total+' 件 · '+
        (data.scope==='named_design_units'?'名前付き設計単位のみ · ':'')+'elaboration 未実施'
      el('prev').disabled=first===0;el('next').disabled=next===null
    }catch(error){
      if(current===ticket&&error.name!=='AbortError'){
        el('rows').replaceChildren();el('status').textContent=error.message
      }
    }
  }
  el('structure').onclick=()=>{if(select.value&&!select.disabled)compareStructure(0,el('revision').value.trim(),select.value)}
  async function compareSections(offset,revision,id){
    sourceColumns()
    setMode('sections')
    request?.abort();request=new AbortController()
    const current=++ticket
    el('status').textContent='仕様を比較中…'
    el('prev').disabled=el('next').disabled=true
    try{
      const params=new URLSearchParams({snapshot:snapshot.snapshotId,artifact:id,revision,start:String(offset)})
      const {response,result}=await readCancellableDiff('/api/v1/spec-section-diff',params,request.signal)
      if(!response.ok)throw Error(result.message||'仕様を比較できません。')
      if(current!==ticket)return
      const data=result.data
      first=data.start;next=data.next;pinned=data.commit;artifact=id
      const rows=document.createDocumentFragment()
      for(const change of data.changes){
        const describe=items=>items.map(n=>n.title+'\n'+n.text).join('\n')
        const label=change.id+' · '+change.kind
        rows.append(cell(label,describe(change.old),change.kind==='add'?'empty':'removed'),
          cell(label,describe(change.new),change.kind==='remove'?'empty':'added'))
        const traces=requirementTraces(change.id)
        if(traces.length){
          const impact=document.createElement('div')
          impact.className='spec-diff-traces'
          const summary=document.createElement('span')
          const reason=['edit','move_and_edit','remove','ambiguous'].includes(change.kind)?'内容の再確認候補':'位置の確認候補'
          summary.textContent=reason+' · 現行関連付け '+traces.length+' 件'
          impact.append(summary)
          for(const trace of traces.slice(0,20)){
            const button=document.createElement('button')
            button.textContent=trace.id+' · '+(trace.reviewState||trace.lifecycle||'状態不明')+' · rev '+(trace.revision??'?')
            button.onclick=()=>{
              el('trace').value=trace.id;el('trace-path').value=''
              compareTrace(0,data.commit,trace.id,'')
            }
            impact.append(button)
          }
          if(traces.length>20)impact.append(document.createTextNode('残りは関連付けIDを指定してください。'))
          rows.append(impact)
        }
      }
      el('rows').replaceChildren(rows);el('rows').scrollTop=0
      el('status').textContent=pinned.slice(0,12)+' · 要求 ID の変更 '+data.total+' 件'
      el('prev').disabled=first===0;el('next').disabled=next===null
    }catch(error){
      if(current===ticket&&error.name!=='AbortError'){
        el('rows').replaceChildren();el('status').textContent=error.message
      }
    }
  }
  el('sections').onclick=()=>{if(select.value&&!select.disabled)compareSections(0,el('revision').value.trim(),select.value)}
  function appendEvidenceReview(host,runId,baseline){
    const review=document.createElement('details'), label=document.createElement('summary')
    label.textContent=runId+' · 旧証跡の再利用判断';review.append(label)
    let loaded=false
    review.ontoggle=async()=>{
      if(!review.open||loaded)return
      loaded=true
      try{
        const {createImpactEvidenceReview}=await import('./impact-evidence-review.mjs')
        review.append(createImpactEvidenceReview({request:coreRequest,snapshot,baseline,runId}))
      }catch(error){loaded=false;const message=document.createElement('p');message.textContent=error.message;review.append(message)}
    }
    host.append(review)
  }
  async function compareImpact(offset=0,baseline=null){
    setMode('impact')
    request?.abort();request=new AbortController()
    const current=++ticket
    el('status').textContent='変更影響を集計中…'
    el('prev').disabled=el('next').disabled=true
    try{
      const params=new URLSearchParams({snapshot:snapshot.snapshotId,start:String(offset)})
      if(baseline)params.set('baseline',baseline)
      const response=await fetch('/api/v1/change-impact?'+params,{
        headers:{'X-SAEL-Session':snapshot.session||''},signal:request.signal})
      const data=await response.json()
      if(!response.ok)throw Error(response.status===409?'比較可能な直前 snapshot がありません。':data.message)
      if(current!==ticket)return
      checkImpactPage(data,snapshot,baseline,offset)
      first=data.start;next=data.next;pinned=data.baselineSnapshotId
      const rows=document.createDocumentFragment()
      const reasons={source_anchor:'原文のアンカー',source_context:'範囲の登録文言は一致・周辺の影響は要確認',requirement_source:'仕様の根拠',
        child_requirement:'子要求',trace_anchor:'関連範囲',outgoing_trace:'関連付け',
        trace_owner:'関連元',trace_target:'関連先',verification_pattern:'検証パタン',
        obligation_pattern:'検証義務のパタン',verification_obligation:'検証義務',
        execution_evidence:'実行証跡',evidence_artifact:'証跡ファイル'}
      const actions={relink:'再関連付け候補',reparse:'再解析候補',review:'再レビュー候補',
        retest:'再検証候補',investigate:'影響調査候補'}
      for(const item of data.items){
        const detail=item.reason?item.root+' → '+item.via+' → '+item.id+' · '+(reasons[item.reason]||item.reason):
          '変更元 · '+(item.beforeDigest||'なし').slice(0,12)+' → '+(item.afterDigest||'なし').slice(0,12)
        const anchorStates={unchanged:'登録文言一致',changed:'登録文言変更',unresolved:'範囲未解決',
          unknown:'文言比較不能',added:'範囲追加',removed:'範囲削除'}
        const cp=item.checkpointReview
        const checks=cp?' · 再確認候補 '+cp.total+' CP: '+cp.items.map(c=>
          c.id+' ('+({pattern:'パタン範囲',linked:'義務リンク',unmapped:'対応未確定'}[c.scope])+')'+
          (c.evidenceCount?' 旧新版の関連証跡 '+c.evidenceCount+'件 '+c.evidenceRunIds.join(', '):' 関連証跡なし')).join(' / ')+
          (cp.total>cp.items.length?' / 以降省略':''):''
        const explanation=cell(item.via,detail+(item.anchorTextState?' · '+anchorStates[item.anchorTextState]:'')+
          (actions[item.requiredAction]?' · '+actions[item.requiredAction]:'')+checks,'equal')
        explanation.classList.add('diff-explanation')
        if(item.reason&&Array.isArray(item.pathVersions)){
          const version=document.createElement('p')
          version.textContent=item.pathVersions.length?'経路を確認できる版 · '+
            item.pathVersions.map(v=>v==='before'?'比較元':'比較先').join(' / '):
            '旧新版の依存をまたぐ候補経路 · 同一版での連続性は未確認'
          explanation.append(version)
        }
        if(item.dependencyCycle){
          const cycle=document.createElement('p')
          cycle.textContent='探索範囲内の循環 · '+item.dependencyCycle.id+' · '+item.dependencyCycle.size+' ノード'
          explanation.append(cycle)
        }
        if(item.incomingDependencies?.total){
          const incoming=document.createElement('details'),title=document.createElement('summary')
          title.textContent='入力依存 '+item.incomingDependencies.total+' 件';incoming.append(title)
          const renderIncoming=dep=>{
            const line=document.createElement('p')
            line.textContent=dep.source+' · '+(reasons[dep.reason]||dep.reason)+' · '+
              dep.versions.map(v=>v==='before'?'比較元':'比較先').join(' / ')
            incoming.append(line)
          }
          for(const dep of item.incomingDependencies.items)renderIncoming(dep)
          if(item.incomingDependencies.total>item.incomingDependencies.items.length){
            const more=document.createElement('button'),message=document.createElement('span')
            more.type='button';more.textContent='入力依存を追加取得'
            let offset=item.incomingDependencies.items.length
            more.onclick=async()=>{
              more.disabled=true;message.textContent='取得中…'
              try{
                const params=new URLSearchParams({snapshot:snapshot.snapshotId,baseline:data.baselineSnapshotId,
                  view:'incoming',target:item.id,start:String(offset)})
                const response=await fetch('/api/v1/change-impact?'+params,{
                  headers:{'X-SAEL-Session':snapshot.session||''},signal:request.signal})
                const page=await response.json()
                if(request.signal.aborted)return
                if(!response.ok||page.snapshotId!==snapshot.snapshotId||page.baselineSnapshotId!==data.baselineSnapshotId||
                  page.target!==item.id)throw Error('入力依存を取得できません。')
                for(const dep of page.items)renderIncoming(dep)
                offset=page.nextOffset;more.hidden=offset==null;message.textContent=''
              }catch(error){if(!request.signal.aborted)message.textContent=error.message}
              finally{more.disabled=false}
            }
            incoming.append(more,message)
          }
          explanation.append(incoming)
        }
        if(cp?.evidenceSummary){
          const s=cp.evidenceSummary, note=document.createElement('p')
          note.textContent='対象 CP '+s.checkpoints+' · 現行結果あり '+s.withCurrentResult+
            ' / なし '+s.withoutCurrentResult+' · 追加・変更された現行証跡あり '+s.withChangedCurrentResult+
            ' · 失敗記録あり '+s.withCurrentFailure+' · 結果競合 '+s.withConflictingCurrentResults+
            ' · 対応未確定 '+s.unmapped+' · 再検証承認は未確認'
          explanation.append(note)
        }
        if(item.dependencyPath?.steps.length){
          const path=document.createElement('details'),summary=document.createElement('summary')
          summary.textContent='依存経路'
          path.append(summary)
          const steps=document.createElement('div')
          const renderStep=step=>{
            const line=document.createElement('p')
            line.textContent=step.source+' → '+step.target+' · '+(reasons[step.reason]||step.reason)+
              ' · '+step.versions.map(v=>v==='before'?'比較元':'比較先').join(' / ')
            return line
          }
          for(const step of item.dependencyPath.steps)steps.append(renderStep(step))
          path.append(steps)
          for(const [version,label] of [['before','比較元のみ'],['after','比較先のみ']]){
            const button=document.createElement('button'),result=document.createElement('div')
            button.type='button';button.textContent=label+'の連続経路を取得'
            let offset=0
            button.onclick=async()=>{
              button.disabled=true
              try{
                const params=new URLSearchParams({snapshot:snapshot.snapshotId,baseline:data.baselineSnapshotId,
                  view:'path-'+version,target:item.id,start:String(offset)})
                const response=await fetch('/api/v1/change-impact?'+params,{
                  headers:{'X-SAEL-Session':snapshot.session||''},signal:request.signal})
                const page=await response.json()
                if(request.signal.aborted)return
                if(!response.ok||page.snapshotId!==data.snapshotId||page.baselineSnapshotId!==data.baselineSnapshotId||
                  page.target!==item.id)throw Error('版別経路を取得できません。')
                if(!page.found){result.textContent='この版に連続した経路はありません。';button.hidden=true;return}
                result.prepend(...page.steps.map(renderStep))
                offset=page.nextOffset
                button.hidden=offset==null
              }catch(error){if(!request.signal.aborted)result.append(document.createTextNode(error.message))}
              finally{button.disabled=false}
            }
            path.append(button,result)
          }
          if(item.dependencyPath.truncated){
            const more=document.createElement('button'),message=document.createElement('span')
            more.type='button';more.textContent='変更元側の経路を取得'
            let offset=item.dependencyPath.steps.length
            const signal=request.signal
            more.onclick=async()=>{
              more.disabled=true;message.textContent='取得中…'
              try{
                const params=new URLSearchParams({snapshot:snapshot.snapshotId,baseline:data.baselineSnapshotId,
                  view:'path',target:item.id,start:String(offset)})
                const response=await fetch('/api/v1/change-impact?'+params,{
                  headers:{'X-SAEL-Session':snapshot.session||''},signal})
                const page=await response.json()
                if(signal.aborted)return
                if(!response.ok||page.snapshotId!==data.snapshotId||page.baselineSnapshotId!==data.baselineSnapshotId||
                   page.target!==item.id)throw Error('依存経路を取得できません。')
                steps.prepend(...page.steps.map(renderStep))
                offset=page.nextOffset
                message.textContent=offset==null?'変更元まで表示しました。':''
                more.hidden=offset==null
              }catch(error){if(!signal.aborted)message.textContent=error.message}
              finally{more.disabled=false}
            }
            path.append(more,message)
          }
          explanation.append(path)
        }
        if(cp&&cp.items.length){
          const list=document.createElement('details'), summary=document.createElement('summary')
          summary.textContent='比較画面で確認';list.append(summary)
          for(const checkpoint of cp.items){
            const row=document.createElement('div'), title=document.createElement('strong')
            title.textContent=checkpoint.id;row.append(title)
            const assessment=checkpoint.revalidationEvidence
            if(assessment){
              const line=document.createElement('p')
              line.textContent='現行結果 '+assessment.currentRunCount+' 件 · 記録値 '+
                (assessment.currentStatuses.join(' / ')||'なし')+' · 追加・変更された現行証跡 '+
                assessment.changedCurrentRunCount+' 件'+
                (assessment.changedCurrentRunIds.length?' · '+assessment.changedCurrentRunIds.join(', '):'')+
                ' · 承認未確認'
              row.append(line)
            }
            const runStates={current:'現行有効',stale:'旧入力版',demo:'DEMO',blocked:'無効',other_profile:'別profile',
              deprecated:'廃止',unknown:'未判定'}
            for(const [side,label] of [['before','比較元'],['after','比較先']]){
              const version=checkpoint.evidenceVersions?.[side]
              if(!version)continue
              const line=document.createElement('p')
              line.textContent=label+' · '+(version.count?version.items.map(run=>
                run.runId+' / '+(runStates[run.runState]||run.runState)+' / 記録値 '+(run.recordedStatus||'不明')+
                ' / '+(run.provenance||'出所不明')).join(' · '):'関連証跡なし')+
                (version.count>version.items.length?' · 以降省略':'')
              row.append(line)
              if(side==='before'){
                const baselineId=pinned
                for(const run of version.items)appendEvidenceReview(row,run.runId,baselineId)
                if(version.count>version.items.length){
                  const form=document.createElement('form'), input=document.createElement('input')
                  input.placeholder='旧版 Run レコード ID';input.required=true;input.maxLength=200
                  input.setAttribute('aria-label','旧版 Run レコード ID')
                  const open=document.createElement('button');open.textContent='指定 Run を確認'
                  const target=document.createElement('div'), message=document.createElement('p')
                  message.setAttribute('role','status')
                  form.append(input,open);row.append(form,message,target)
                  form.onsubmit=event=>{
                    event.preventDefault();const id=input.value.trim()
                    if(!/^[A-Z][A-Z0-9_-]{0,199}$/.test(id)){message.textContent='Run レコード ID を確認してください。';return}
                    message.textContent='指定した Run の評価を開きます。';target.replaceChildren()
                    appendEvidenceReview(target,id,baselineId);target.querySelector('details').open=true
                  }
                }
              }
            }
            list.append(row)
            if(!item.present||!checkpoint.requirementIds?.length)continue
            const select=document.createElement('select')
            select.setAttribute('aria-label',checkpoint.id+' の要求')
            for(const id of checkpoint.requirementIds)select.add(new Option(id,id))
            const open=document.createElement('button');open.type='button'
            open.textContent=checkpoint.id+' を開く'
            open.onclick=()=>{
              dialog.close()
              openImpactCheckpoint({patternId:item.id,requirementId:select.value,checkpointId:checkpoint.id})
            }
            row.append(select,open)
          }
          explanation.append(list)
        }
        rows.append(cell(item.id,item.kind+' · '+item.change,item.change==='removed'?'removed':'equal'),explanation)
      }
      el('columns').innerHTML='<strong>対象 / 変更</strong><strong>影響の根拠</strong>'
      el('rows').replaceChildren(rows);el('rows').scrollTop=0
      el('status').textContent=pinned.slice(0,12)+' → '+data.snapshotId.slice(0,12)+
        ' · '+data.total+' 件 · 影響候補は承認や再検証の結果を示しません'
      el('prev').disabled=first===0;el('next').disabled=next===null
    }catch(error){
      if(current===ticket&&error.name!=='AbortError'){
        el('rows').replaceChildren();el('status').textContent=error.message
      }
    }
  }
  el('impact').onclick=()=>compareImpact()
  async function compareRetest(offset=0,baseline=null){
    setMode('retest');retestDraft.hide();request?.abort();request=new AbortController()
    const current=++ticket
    el('status').textContent='再検証候補を集計中…'
    el('prev').disabled=el('next').disabled=true
    try{
      const params=new URLSearchParams({snapshot:snapshot.snapshotId,start:String(offset),view:'retest'})
      if(baseline)params.set('baseline',baseline)
      const response=await fetch('/api/v1/change-impact?'+params,{
        headers:{'X-SAEL-Session':snapshot.session||''},signal:request.signal})
      const data=await response.json()
      if(!response.ok)throw Error(response.status===409?'比較可能な snapshot がありません。':data.message)
      if(current!==ticket)return
      checkImpactPage(data,snapshot,baseline,offset)
      first=data.start;next=data.next;pinned=data.baselineSnapshotId
      retestDraft.show(data)
      const rows=document.createDocumentFragment()
      for(const item of data.items){
        const obligation=cell(item.obligationId||item.unresolvedId,
          [item.requirementId,'profile '+item.profileId].filter(Boolean).join(' · '),'equal')
        obligation.classList.add('diff-explanation')
        const detail=item.obligationId?'関連先 '+item.targetCount+' 件 · 変更元 '+item.reasons.join(', ')+
          (item.detailsTruncated?' …':''):'未解決 · '+item.reason
        const explanation=cell('',detail,'equal')
        explanation.classList.add('diff-explanation')
        const draftControl=retestDraft.row(item)
        if(draftControl)obligation.append(draftControl)
        const targets=document.createElement('div')
        explanation.append(targets)
        function showTargets(items){
          targets.replaceChildren()
          for(const target of items){
          const button=document.createElement('button');button.type='button'
          button.textContent=target.patternId+' / '+target.checkpointId
          button.disabled=!item.requirementId
          button.onclick=()=>{dialog.close();openImpactCheckpoint({...target,requirementId:item.requirementId})}
          targets.append(button)
          }
        }
        showTargets(item.targets||[])
        if(item.targetCount>item.targets?.length){
          const prev=document.createElement('button'),nextPage=document.createElement('button'),note=document.createElement('small')
          prev.type=nextPage.type='button';prev.textContent='前の関連先';nextPage.textContent='次の関連先'
          explanation.append(prev,note,nextPage)
          const initial=item.targets.length
          function display(start,items){
            showTargets(items)
            note.textContent=' 関連先 '+(start+1)+'–'+(start+items.length)+' / '+item.targetCount+' '
            prev.disabled=!start;nextPage.disabled=start+items.length>=item.targetCount
            prev.onclick=()=>load(start===initial?0:start-50)
            nextPage.onclick=()=>load(start+items.length)
          }
          async function load(start){
            if(!start)return display(0,item.targets)
            prev.disabled=nextPage.disabled=true;note.textContent='取得中…'
            const query=new URLSearchParams({snapshot:data.snapshotId,baseline:data.baselineSnapshotId,
              view:'retest-links',target:item.obligationId,start:String(start-initial)})
            try{
              const response=await coreRequest('/api/v1/change-impact?'+query,{
                headers:{'X-SAEL-Session':snapshot.session||''},signal:request.signal})
              const page=await response.json()
              if(current!==ticket)return
              if(!response.ok||page.target!==item.obligationId||page.snapshotId!==data.snapshotId||
                page.baselineSnapshotId!==data.baselineSnapshotId||page.profileId!==data.profileId||
                page.start!==start-initial||page.total!==item.targetCount-initial)throw Error()
              display(start,page.items)
            }catch(error){
              if(current!==ticket)return
              display(0,item.targets);note.textContent+=' 続きを取得できません。比較版を確認してください。'
            }
          }
          display(0,item.targets)
        }
        rows.append(obligation,explanation)
      }
      el('columns').innerHTML='<strong>検証義務</strong><strong>パタン・根拠</strong>'
      el('rows').replaceChildren(rows);el('rows').scrollTop=0
      el('status').textContent=pinned.slice(0,12)+' → '+data.snapshotId.slice(0,12)+' · '+data.total+
        ' 件 · 計画候補。実行・承認は行いません。'
      el('prev').disabled=first===0;el('next').disabled=next===null
    }catch(error){if(current===ticket&&error.name!=='AbortError'){
      el('rows').replaceChildren();el('status').textContent=error.message
    }}
  }
  el('retest').onclick=()=>compareRetest(0,mode==='impact'||mode==='retest'?pinned:null)
  el('prev-change').onclick=()=>{if(mode==='source'&&previousChange!==null)compare(previousChange,pinned,artifact)}
  el('next-change').onclick=()=>{if(mode==='source'&&nextChange!==null)compare(nextChange,pinned,artifact)}
  el('form').onsubmit=event=>{
    event.preventDefault()
    if(select.value&&!select.disabled)compare(1,el('revision').value.trim(),select.value)
  }
  el('prev').onclick=()=>mode==='retest'?compareRetest(Math.max(0,first-100),pinned):
    mode==='impact'?compareImpact(Math.max(0,first-100),pinned):
    mode==='trace'?compareTrace(Math.max(0,first-100),pinned,artifact):
    mode==='pattern'?comparePattern(Math.max(0,first-100),pinned,artifact):
    mode==='structure'?compareStructure(Math.max(0,first-100),pinned,artifact):
    mode==='sections'?compareSections(Math.max(0,first-100),pinned,artifact):
    compare(Math.max(1,first-192),pinned,artifact)
  el('next').onclick=()=>{if(next!==null){if(mode==='retest')compareRetest(next,pinned)
    else if(mode==='impact')compareImpact(next,pinned)
    else if(mode==='trace')compareTrace(next,pinned,artifact)
    else if(mode==='pattern')comparePattern(next,pinned,artifact)
    else if(mode==='structure')compareStructure(next,pinned,artifact)
    else if(mode==='sections')compareSections(next,pinned,artifact)
    else compare(next,pinned,artifact)}}
  return {openTrace(id){
    el('trace').value=id
    el('trace-path').value=''
    if(!dialog.open)dialog.showModal()
    compareTrace(0,el('revision').value.trim()||'HEAD',id,'')
  }}
}
