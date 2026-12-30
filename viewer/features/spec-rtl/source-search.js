import {request as fetch} from '../../services/connection.mjs'
import {nextBatchedGlobalSourcePage,nextGlobalSourcePage,rememberSourcePage} from './global-source-search.mjs'
import {createCandidateCompare} from './candidate-compare.mjs'
import {rightSearchPane,usesRtlFilePicker,sourceSearchShortcut} from './source-search-target.mjs'
import {bindResultListNavigation} from '../../components/result-list-navigation.mjs'

export function setupSourceSearch(getFile,getFiles=()=>[],worker,getArtifact=id=>getFiles().find(file=>file.id===id)){
  const dialog=document.createElement('dialog')
  dialog.id='source-search'
  dialog.setAttribute('aria-label','原文を検索')
  dialog.innerHTML='<header><strong>原文を検索</strong><button type="button" data-restore hidden>前回の検索を復元</button><button data-close>閉じる</button></header>'+
    '<form><fieldset data-rtl-files hidden><legend>検索対象 RTL</legend><label>パスで絞り込み <input data-file-filter type="search" maxlength="128"></label>'+
    '<label>ファイル <select data-file-select></select></label><button type="button" data-file-prev disabled>前の一覧</button>'+
    '<span data-file-count aria-live="polite"></span><button type="button" data-file-next disabled>次の一覧</button></fieldset>'+
    '<label data-global-scope hidden>検索範囲 <select><option value="project">プロジェクト全体</option>'+
    '<option value="visible">比較中の原文</option></select></label>'+
    '<label>文字列（大文字小文字を区別） <input type="search" required maxlength="128"></label><button>検索</button></form>'+
    '<div data-scan-tools hidden><small data-scan-scope></small><button data-pause hidden>一時停止</button>'+
    '<button data-resume hidden>続きから検索</button><button data-skip-file hidden>次のファイルへ</button></div>'+
    '<form data-structure hidden><label>モジュール <input name="module" required maxlength="256"></label>'+
    '<label>信号 <input name="symbol" required maxlength="256"></label>'+
    '<label>構文 <select name="mode"><option value="write">書込み</option><option value="read">読出し</option>'+
    '<option value="control">制御</option><option value="upstream">上流依存</option>'+
    '<option value="downstream">下流依存</option></select></label><button>RTL候補を検索</button></form>'+
    '<form data-trace hidden><p>要求の受入条件に登録された観測信号を検索します。</p>'+
    '<label>要求 <input name="requirement" required readonly></label>'+
    '<label>モジュール <input name="module" required maxlength="256"></label><button>対応候補を検索</button></form>'+
    '<p role="status"></p><div data-results></div><nav><button data-prev disabled>前の結果</button><button data-next disabled>次の結果</button><button data-retry hidden>検索を再試行</button></nav>'
  document.body.append(dialog)
  const input=dialog.querySelector('form input:not([data-file-filter])'), status=dialog.querySelector('[role=status]')
  const scopeLabel=dialog.querySelector('[data-global-scope]'),scopeSelect=scopeLabel.querySelector('select')
  const tools=dialog.querySelector('[data-scan-tools]'),scopeText=dialog.querySelector('[data-scan-scope]')
  const pause=dialog.querySelector('[data-pause]'),resume=dialog.querySelector('[data-resume]')
  const skipFile=dialog.querySelector('[data-skip-file]')
  let visibleFiles=[],resumeAt=null,skipTo=null
  const pausedScans=new Map()
  const rtlFiles=dialog.querySelector('[data-rtl-files]'), filter=dialog.querySelector('[data-file-filter]')
  const fileSelect=dialog.querySelector('[data-file-select]')
  const rightKind=()=>document.getElementById('right-kind')?.value||''
  let rtlCatalog=[], rtlById=new Map(), rtlInitialized=false, fileTicket=0, fileTimer, pendingRtlTerm=null, fileOffset=0
  const filePrev=dialog.querySelector('[data-file-prev]'), fileNext=dialog.querySelector('[data-file-next]')
  function initRtlCatalog(){
    if(worker||rtlInitialized)return
    rtlCatalog=getFiles().filter(f=>f.artifactKind==='rtl')
    rtlById=new Map(rtlCatalog.map(f=>[f.id,f]));rtlInitialized=true
  }
  function showRtlFiles(ids,total){
    const selected=file?.id
    fileSelect.replaceChildren(new Option('選択してください',''))
    for(const id of ids){const f=rtlById.get(id);if(f)fileSelect.add(new Option(f.path||f.id,f.id))}
    if(selected&&rtlById.has(selected)&&!ids.includes(selected))fileSelect.add(new Option(file.path||file.id,file.id))
    if(selected&&rtlById.has(selected))fileSelect.value=selected
    dialog.querySelector('[data-file-count]').textContent=total?`${fileOffset+1}–${Math.min(fileOffset+100,total)} / ${total}`:'0 件'
    filePrev.disabled=fileOffset===0;fileNext.disabled=fileOffset+100>=total
  }
  function fillRtlFiles(offset=0){
    fileOffset=offset
    filePrev.disabled=fileNext.disabled=true
    const ticket=++fileTicket, term=filter.value
    clearTimeout(fileTimer)
    if(!worker){
      const key=term.normalize('NFKC').toLowerCase()
      const matches=rtlCatalog.filter(f=>(f.path||f.id).normalize('NFKC').toLowerCase().includes(key))
      showRtlFiles(matches.slice(offset,offset+100).map(f=>f.id),matches.length);return
    }
    worker.postMessage({type:'file-search-cancel',side:'rtl-dialog'})
    fileTimer=setTimeout(()=>worker.postMessage({type:'file-search',side:'rtl-dialog',ticket,term,offset}),term&&offset===0?120:0)
  }
  worker?.addEventListener('message',({data})=>{
    if(data?.type==='file-search'&&data.side==='rtl-dialog'&&data.ticket===fileTicket){
      if(data.error){status.textContent='RTL 索引を取得できません。再検索してください。';pendingRtlTerm=null;return}
      rtlById.clear()
      if(file)rtlById.set(file.id,file)
      for(const entry of data.entries||[])if(entry)rtlById.set(entry.id,entry)
      if(!file&&pendingRtlTerm!==null&&data.total===1)file=rtlById.get(data.ids[0])||null
      showRtlFiles(data.ids,data.total)
      if(pendingRtlTerm!==null){
        const term=pendingRtlTerm;pendingRtlTerm=null
        if(file){input.value=term;dialog.querySelector('form').requestSubmit()}
        else status.textContent='検索する RTL ファイルを選択してください。'
      }
    }
  })
  dialog.addEventListener('close',()=>{
    ++fileTicket;clearTimeout(fileTimer);pendingRtlTerm=null
    if(worker)rtlById.clear()
    worker?.postMessage({type:'file-search-cancel',side:'rtl-dialog'})
  })
  filter.oninput=()=>fillRtlFiles()
  filePrev.onclick=()=>fillRtlFiles(Math.max(0,fileOffset-100))
  fileNext.onclick=()=>fillRtlFiles(fileOffset+100)
  fileSelect.onchange=()=>{
    controller?.abort();cursor=null;history=null;results.replaceChildren();next.disabled=prev.disabled=true
    file=rtlById.get(fileSelect.value)||null
    searchReady=false
    offerRestore()
    dialog.querySelector('form').hidden=false
    status.textContent=file?.path||'RTLファイルを選択してください。'
  }
  const results=dialog.querySelector('[data-results]'), next=dialog.querySelector('[data-next]')
  const prev=dialog.querySelector('[data-prev]')
  const structure=dialog.querySelector('[data-structure]')
  const trace=dialog.querySelector('[data-trace]')
  const lazyDetails=(label,render)=>{
    const details=document.createElement('details'), summary=document.createElement('summary')
    summary.textContent=label;details.append(summary)
    const populate=()=>{
      if(!details.open)return
      details.removeEventListener('toggle',populate)
      render(details)
    }
    details.addEventListener('toggle',populate)
    return details
  }
  const rankDetails=candidate=>{
    return lazyDetails('順位の根拠 · '+candidate.score+' / 100 · 既知重み '+candidate.knownWeight,details=>{
      for(const [name,feature] of Object.entries(candidate.featureValues||{})){
        const row=document.createElement('p')
        row.textContent=name+' ('+feature.weight+'): '+(feature.value===null?'未確認':feature.value+' · '+feature.evidence)
        details.append(row)
      }
    })
  }
  const conditionDetails=(condition,text)=>{
    return lazyDetails(condition.acceptanceId+' · 条件式の構造（受入条件フィールド）',details=>{
    const bytes=new TextEncoder().encode(text), decoder=new TextDecoder()
    const treeNode=tree=>{
      const item=document.createElement('li')
      const quote=decoder.decode(bytes.slice(tree.startByte,tree.endByte))
      item.textContent=tree.kind+' · '+quote+(tree.reason?' · '+tree.reason:'')
      const children=[tree.left,tree.right,tree.operand].filter(Boolean)
      if(children.length){
        const list=document.createElement('ul')
        for(const child of children)list.append(treeNode(child))
        item.append(list)
      }
      return item
    }
    const list=document.createElement('ul');list.append(treeNode(condition.tree));details.append(list)
    })
  }
  const outcomeDetails=(description,ac)=>{
    return lazyDetails(ac.id+' · 期待値・時点・例外の構造',details=>{
    const row=text=>{const p=document.createElement('p');p.textContent=text;details.append(p)}
    const expected=description.expected, timing=description.timing
    row(expected.kind==='observed_equality'?'観測等値 · '+expected.target.text+' = '+expected.value.text:
      '期待値は未解釈 · '+ac.expected)
    if(timing.kind==='phase_labels'){
      row('時点表記 · '+timing.phases.map(p=>p.phase+'['+p.index+']').join(' / '))
      row('clock・latency は未確定'+(timing.reference?' · 参照未解決 '+timing.reference:''))
    }else row('時点は未解釈 · '+ac.timing)
    for(const exception of description.exceptions)row('例外は未確認 · '+exception.text)
    })
  }
  const appendBooleanDetails=(checks,details,includeNote=true)=>{
    for(const check of checks){
      const p=document.createElement('p')
      const label={consistent_two_state:'仮定下で一致',counterexample_two_state:'反例あり',unknown:'未判定'}[check.status]
      p.textContent=check.acceptanceId+' · '+label+(check.reason?' · '+check.reason:'')+
        (check.inputs?' · '+JSON.stringify(check.inputs)+' → '+check.actual+' / 期待 '+check.expected:'')
      details.append(p)
      if(check.fourState){
        const four=check.fourState, line=document.createElement('p')
        const status={counterexample_four_state:'反例あり',consistent_when_guard_true:'条件が真の範囲で一致',unknown:'未判定'}[four.status]
        line.textContent='四値 X/Z · '+status+(four.reason?' · '+four.reason:'')+
          (four.inputs?' · '+JSON.stringify(four.inputs)+' → '+four.actual+' / 期待 '+four.expected:'')+
          (four.unknownGuards?' · 条件不明 '+four.unknownGuards+' 組合せ':'')
        details.append(line)
      }
    }
    if(includeNote){
      const note=document.createElement('p')
      note.textContent='同名信号を独立した1ビット入力と仮定。型、時系列、階層は未確認です。四値では条件が真の組合せを照合します。'
      details.append(note)
    }
  }
  const booleanDetails=checks=>lazyDetails('二値条件の照合',details=>appendBooleanDetails(checks,details))
  function deferredBooleanDetails(candidate,group,requirement,module,signal){
    const details=document.createElement('details'), summary=document.createElement('summary')
    summary.textContent='二値条件の照合';details.append(summary)
    let loaded=false, pending=false
    async function load(offset=0){
      if(pending||signal.aborted)return
      pending=true
      const status=document.createElement('p');status.textContent='照合中…';details.append(status)
      try{
        const query=new URLSearchParams({snapshot:dialog.dataset.snapshot,artifact:candidate.artifact,
          module,requirement,checkSignal:group.signal,
          checkStart:String(candidate.byteStart),checkEnd:String(candidate.byteEnd),checkOffset:String(offset)})
        const response=await fetch('/api/v1/rtl-candidates?'+query,{signal,
          headers:{'X-SAEL-Session':dialog.dataset.session||''}})
        if(!response.ok)throw Error('照合を取得できません。版と候補を確認してください。')
        const data=await response.json()
        if(signal.aborted)return
        status.remove();appendBooleanDetails(data.checks,details,offset===0);loaded=true
        if(data.nextOffset!==null){
          const more=document.createElement('button');more.type='button';more.textContent='次の受入条件を照合'
          more.onclick=()=>{more.remove();load(data.nextOffset)}
          details.append(more)
        }
      }catch(error){
        if(!signal.aborted){
          status.textContent=error.message+' '
          const retry=document.createElement('button');retry.type='button';retry.textContent='再試行'
          retry.onclick=()=>{status.remove();load(offset)};status.append(retry)
        }
      }
      finally{pending=false}
    }
    details.addEventListener('toggle',()=>{if(details.open&&!loaded&&!pending)load()})
    return details
  }
  let pane='spec',file=null,cursor=null,term='',controller=null,pageStart=null,history=null,globalMode=null
  // Keep only navigation metadata in this tab. Results are fetched again
  // against the same snapshot when the user returns to the search.
  const savedSearches=new Map(), restoreButton=dialog.querySelector('[data-restore]')
  let searchScope=null, searchReady=false
  const retry=dialog.querySelector('[data-retry]')
  let retryAction=null
  bindResultListNavigation(input,results,{enabled:()=>searchReady&&input.value===term})
  let interaction=0
  // A restored search may finish after the user has already moved or scrolled.
  for(const type of ['pointerdown','keydown','wheel','focusin'])
    dialog.addEventListener(type,()=>interaction++,{passive:true})
  function scopeKey(global=false){
    const scope=global&&scopeSelect.value==='visible'?visibleFiles.map(f=>[f.id,f.hash]):null
    return JSON.stringify([dialog.dataset.snapshot,global?'global':pane,global?'':file?.id,global?'':file?.hash,scope])
  }
  function scanTools(){
    tools.hidden=!globalMode
    pause.hidden=resume.hidden=skipFile.hidden=true
    resumeAt=skipTo=null
    if(!globalMode)return
    const visible=scopeSelect.value==='visible'
    const files=visibleFiles.map(f=>f.path).join(' · ')
    scopeText.textContent=(visible?'比較中の原文 '+visibleFiles.length+' 件 · '+(files||'対象なし'):
      '仕様書・RTL・検証コード · ログを除く')+' · 版 '+(dialog.dataset.snapshot||'').slice(0,12)
    scopeText.title=scopeText.textContent
    const saved=pausedScans.get(searchScope)
    if(saved){
      input.value=saved.term
      resume.hidden=false
      status.textContent='前回の検索は未完了です。'+cursorLabel(saved.position)+' から再開できます。'
    }
  }
  const cursorLabel=pos=>'ファイル '+(pos.index+1)+' · L'+pos.position.line+':'+pos.position.column
  function pauseGlobal(){
    if(!globalMode||!resumeAt||controller?.signal.aborted)return
    const saved={position:resumeAt,term,history}
    controller.abort()
    pausedScans.delete(searchScope);pausedScans.set(searchScope,saved)
    if(pausedScans.size>6)pausedScans.delete(pausedScans.keys().next().value)
    pause.hidden=true;resume.hidden=false
    status.textContent='検索未完了 · '+cursorLabel(saved.position)+' から再開できます。'
  }
  pause.onclick=()=>{pauseGlobal();resume.focus()}
  resume.onclick=()=>{
    const saved=pausedScans.get(searchScope)
    if(!saved||saved.term!==input.value)return
    term=saved.term;history=saved.history
    scanGlobal(saved.position)
  }
  skipFile.onclick=()=>{
    if(!skipTo||!searchReady||input.value!==term)return
    history=rememberSourcePage(history,pageStart)
    scanGlobal(skipTo)
  }
  scopeSelect.onchange=()=>{
    if(!globalMode)return
    pauseGlobal();controller?.abort();controller=null
    cursor=null;history=null;next.disabled=prev.disabled=true;results.replaceChildren()
    offerRestore(true)
    status.textContent='検索範囲を変更しました。'
    scanTools()
  }
  function rememberSearch(){
    if(!searchReady||!searchScope||!term)return
    savedSearches.delete(searchScope)
    savedSearches.set(searchScope,{term,filter:usesRtlFilePicker(pane,file,rightKind())?filter.value:'',start:structuredClone(pageStart),history,
      scroll:dialog.scrollTop,resultScroll:results.scrollTop,
      focus:[...results.querySelectorAll('button')].indexOf(document.activeElement)})
    if(savedSearches.size>12)savedSearches.delete(savedSearches.keys().next().value)
  }
  function offerRestore(global=false){
    searchReady=false
    retry.hidden=true;retryAction=null
    searchScope=scopeKey(global)
    restoreButton.hidden=!savedSearches.has(searchScope)
  }
  restoreButton.onclick=async()=>{
    const saved=savedSearches.get(searchScope)
    if(!saved)return
    term=input.value=saved.term
    history=saved.history
    if(!globalMode&&usesRtlFilePicker(pane,file,rightKind())){filter.value=saved.filter;fillRtlFiles()}
    const started=interaction
    const pending=(globalMode?scanGlobal:scan)(structuredClone(saved.start))
    const restoringController=controller
    await pending
    if(!dialog.open||controller!==restoringController||restoringController?.signal.aborted||interaction!==started)return
    const target=results.querySelectorAll('button')[saved.focus]
    target?.focus({preventScroll:true})
    dialog.scrollTop=saved.scroll
    results.scrollTop=saved.resultScroll
  }
  // Capture the result position before a jump closes the dialog.
  results.addEventListener('click',rememberSearch,true)
  async function requestPage(params,signal,endpoint='/api/v1/source-search'){
    const searchId=crypto.randomUUID().replaceAll('-','')
    params.set('searchId',searchId)
    const session=dialog.dataset.session||''
    const cancel=()=>{
      fetch('/api/v1/source-search/cancel',{method:'POST',keepalive:true,
        headers:{'Content-Type':'application/json','X-SAEL-Session':session,'X-SAEL-Confirm':'yes'},
        body:JSON.stringify({searchId})}).catch(()=>{})
    }
    signal.addEventListener('abort',cancel,{once:true})
    try{
      if(signal.aborted){cancel();throw new DOMException('Aborted','AbortError')}
      const response=await fetch(endpoint+'?'+params,{signal,headers:{'X-SAEL-Session':session}})
      return {status:response.status,ok:response.ok,data:response.ok?await response.json():null}
    }finally{signal.removeEventListener('abort',cancel)}
  }
  function appendTraceButton(source,item){
    const button=document.createElement('button')
    button.type='button'
    button.textContent='一致範囲の関連要求'
    button.onclick=()=>{
      dialog.close()
      window.dispatchEvent(new CustomEvent('sael:source-trace',{detail:{
        artifact:source.id,hash:source.hash,line:item.line,column:item.column,
        endColumn:item.column+Array.from(term).length}}))
    }
    results.append(button)
  }
  function open(target,forceRtl=false){
    rtlFiles.hidden=true
    globalMode=null
    scopeLabel.hidden=true;scanTools()
    dialog.querySelector('header strong').textContent='原文を検索'
    dialog.setAttribute('aria-label','原文を検索')
    pane=target||'spec'
    file=getFile(pane)
    if(forceRtl&&file?.artifactKind!=='rtl')file=null
    offerRestore()
    if(forceRtl||usesRtlFilePicker(pane,file,rightKind())){
      if(file)rtlById.set(file.id,file)
      initRtlCatalog();rtlFiles.hidden=false;filter.value='';fillRtlFiles()
    }
    controller?.abort();cursor=null;history=null;results.replaceChildren();next.disabled=prev.disabled=true
    status.textContent=file?.path||'検索できる原文がありません。'
    dialog.querySelector('form').hidden=!file&&pane!=='rtl'
    structure.hidden=!(target==='rtl'&&file)
    trace.hidden=true
    dialog.showModal()
    if(file){input.focus();input.select()}
  }
  function openGlobal(){
    rtlFiles.hidden=true
    controller?.abort();globalMode=true;file=null;cursor=null;history=null
    scopeLabel.hidden=false
    const seen=new Set()
    visibleFiles=[]
    for(const id of ['spec','rtl','verification']){
      const f=getFile(id)
      if(!f?.id||!f.hash||seen.has(f.id)||!['spec','rtl','test','uvm','checker','sva','coverage'].includes(f.artifactKind))continue
      seen.add(f.id);visibleFiles.push(f)
    }
    offerRestore(true)
    dialog.querySelector('header strong').textContent='全体原文検索'
    dialog.setAttribute('aria-label','全体原文検索')
    results.replaceChildren();next.disabled=prev.disabled=true
    status.textContent='全体原文を検索できます。'
    scanTools()
    dialog.querySelector('form').hidden=false
    structure.hidden=true
    trace.hidden=true
    dialog.showModal();input.focus();input.select()
  }
  async function scanGlobal(start={index:0,position:{line:1,column:1}}){
    retry.hidden=true;retryAction=null
    searchReady=false
    controller?.abort()
    const current=controller=new AbortController()
    pageStart=start;cursor=null;results.replaceChildren();next.disabled=prev.disabled=true
    const visible=scopeSelect.value==='visible'
    const files=visibleFiles
    skipTo=null;skipFile.hidden=true;resume.hidden=true;pausedScans.delete(searchScope)
    if(visible&&!files.length){
      status.textContent='比較中に検索できる原文がありません。仕様書やコードの原文を開いてください。'
      return
    }
    resumeAt=start;pause.hidden=false
    status.textContent='検索中… '+cursorLabel(start)
    try{
      const read=async(params,signal,endpoint)=>{
        for(let attempt=0;attempt<5;attempt++){
          const response=await requestPage(params,signal,endpoint)
          if(response.ok)return response.data
          if(response.status!==429)throw Error('全体原文を検索できません。版を確認してください。')
          await new Promise((resolve,reject)=>{
            const abort=()=>{clearTimeout(timer);reject(new DOMException('Aborted','AbortError'))}
            const timer=setTimeout(()=>{signal.removeEventListener('abort',abort);resolve()},150*2**attempt)
            if(signal.aborted)abort();else signal.addEventListener('abort',abort,{once:true})
          })
        }
        throw Error('検索枠が混み合っています。')
      }
      const progress=(index,total,position,from)=>{
        resumeAt=position||from;pageStart=from
        status.textContent='検索中 · '+Math.min(index+1,total)+' / '+total+' ファイル · L'+resumeAt.position.line
      }
      const page=visible?await nextGlobalSourcePage(files,start,(f,pos,signal)=>
        read(new URLSearchParams({artifact:f.id,hash:f.hash,term,...pos}),signal,'/api/v1/source-search'),current.signal,progress):
        await nextBatchedGlobalSourcePage(start,(pos,signal)=>
          read(new URLSearchParams({snapshot:dialog.dataset.snapshot,term,index:String(pos.index),...pos.position}),
            signal,'/api/v1/global-source-search'),current.signal,progress)
      if(current.signal.aborted)return
      resumeAt=null;pause.hidden=true
      cursor=page.next
      const source=page.file
      const total=visible?files.length:page.total
      if(source&&cursor?.index===page.index&&page.index+1<total){
        skipTo={index:page.index+1,position:{line:1,column:1}}
        skipFile.hidden=false
      }
      for(const item of page.items){
        const button=document.createElement('button');button.type='button'
        button.textContent=page.file.path+' · L'+item.line+':'+item.column+'  '+item.preview
        button.onclick=()=>{
          dialog.close()
          window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact:page.file.id,
            hash:page.file.hash,search:true,span:{startLine:item.line,endLine:item.line,
              startColumn:item.column,endColumn:item.column+Array.from(term).length}}}))
        }
        results.append(button)
        if(source?.artifactKind==='rtl')appendTraceButton(source,item)
      }
      const prefix=source?(source.artifactKind+' · '+source.path+' · '+(page.index+1)+' / '+total+' ファイル · '):''
      status.textContent=prefix+(source?page.items.length+' 件':history?'残りの範囲に一致なし':'検索範囲に一致なし')+
        (cursor?' · 続きあり':' · 終了')
      next.disabled=!cursor;prev.disabled=!history
      searchReady=true;rememberSearch()
    }catch(error){if(!current.signal.aborted){
      const retryAt=resumeAt||start
      pause.hidden=true;resumeAt=null
      status.textContent=error.message+' · 検索未完了 · '+cursorLabel(retryAt)
      retryAction=()=>scanGlobal(retryAt);retry.hidden=false
    }}
  }
  async function scan(start={line:1,column:1}){
    retry.hidden=true;retryAction=null
    searchReady=false
    controller?.abort()
    const current=new AbortController()
    controller=current;next.disabled=true
    results.replaceChildren();prev.disabled=true
    status.textContent='検索中…'
    try{
      let position=start
      pageStart=start
      let page
      do{
        const params=new URLSearchParams({artifact:file.id,hash:file.hash,term,
          line:String(position.line),column:String(position.column)})
        let response
        for(let attempt=0;attempt<5;attempt++){
          response=await requestPage(params,current.signal)
          if(response.status!==429)break
          if(attempt===4)throw Error('検索が混み合っています。再度検索してください。')
          status.textContent='検索枠の空きを待っています…'
          await new Promise((resolve,reject)=>{
            const signal=current.signal
            const abort=()=>{clearTimeout(timer);reject(new DOMException('Aborted','AbortError'))}
            const timer=setTimeout(()=>{signal.removeEventListener('abort',abort);resolve()},150*2**attempt)
            if(signal.aborted)abort()
            else signal.addEventListener('abort',abort,{once:true})
          })
        }
        if(!response.ok)throw Error('原文を検索できません。')
        page=response.data
        if(current.signal.aborted)return
        position=page.next
        if(!page.items.length&&position){
          status.textContent=file.path+' · L'+position.line+' を検索中…'
        }
      }while(!page.items.length&&position)
      cursor=page.next
      for(const item of page.items){
        const button=document.createElement('button')
        button.type='button'
        button.textContent='L'+item.line+':'+item.column+'  '+item.preview
        button.onclick=()=>{
          dialog.close()
          window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{
            artifact:file.id,hash:file.hash,pane,search:true,span:{startLine:item.line,endLine:item.line,
              startColumn:item.column,endColumn:item.column+Array.from(term).length}}}))
        }
        results.append(button)
        if(pane==='rtl'&&file.artifactKind==='rtl'){
          appendTraceButton(file,item)
        }
      }
      status.textContent=file.path+' · '+page.items.length+' 件'+(cursor?' · 続きあり':' · 終了')
      next.disabled=!cursor
      prev.disabled=!history
      searchReady=true;rememberSearch()
    }catch(error){if(controller===current&&!current.signal.aborted&&error.name!=='AbortError'){
      status.textContent=error.message;retryAction=()=>scan(start);retry.hidden=false
    }}
  }
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  trace.onsubmit=async event=>{
    event.preventDefault()
    searchReady=false
    if(!file||trace.hidden)return
    controller?.abort()
    const current=controller=new AbortController(), data=new FormData(trace)
    const q=new URLSearchParams({snapshot:dialog.dataset.snapshot,artifact:file.id,
      module:data.get('module'),requirement:data.get('requirement'),deferChecks:'1'})
    results.replaceChildren();next.disabled=prev.disabled=true;status.textContent='要求の観測信号を検索中…'
    try{
      const response=await fetch('/api/v1/rtl-candidates?'+q,{signal:current.signal,
        headers:{'X-SAEL-Session':dialog.dataset.session||''}})
      if(!response.ok)throw Error('要求とRTLの版、モジュールを確認してください。')
      const page=await response.json()
      if(current.signal.aborted)return
      const comparison=createCandidateCompare({dialog,results,sources:page.sources||[],getArtifact,
        request:fetch,session:dialog.dataset.session||'',signal:current.signal,requirementId:page.requirementId})
      status.textContent=page.requirementId+' · 仕様の識別子と構文による候補 · 承認は未実施'
      const dependency=document.createElement('section')
      dependency.hidden=true
      results.append(dependency)
      let dependencyRequest=0
      const addButton=(label,action)=>{
        const button=document.createElement('button');button.type='button';button.textContent=label
        button.onclick=action;return button
      }
      const inspect=async(signal,direction)=>{
        const serial=++dependencyRequest
        dependency.hidden=false;dependency.replaceChildren(document.createTextNode('依存を探索中…'))
        dependency.scrollIntoView({block:'nearest'})
        const query=new URLSearchParams({snapshot:dialog.dataset.snapshot,artifact:file.id,
          module:data.get('module'),symbol:signal,mode:direction})
        try{
          const response=await fetch('/api/v1/rtl-candidates?'+query,{signal:current.signal,
            headers:{'X-SAEL-Session':dialog.dataset.session||''}})
          if(!response.ok)throw Error('依存を取得できません。')
          const trace=await response.json()
          if(current.signal.aborted||serial!==dependencyRequest)return
          const title=document.createElement('strong')
          title.textContent=signal+' · '+(direction==='upstream'?'上流':'下流')+' · 構文依存 '+trace.edges.length+
            ' 件'+(trace.truncated?' · 探索上限':'')
          dependency.replaceChildren(title,addButton('閉じる',()=>{dependencyRequest++;dependency.hidden=true}),
            addButton('逆方向',()=>inspect(signal,direction==='upstream'?'downstream':'upstream')))
          const note=document.createElement('p')
          note.textContent='構文上の候補です。階層接続、クロック、意味は未確認。'
          dependency.append(note)
          let offset=0
          const more=addButton('続きを表示',()=>append())
          function append(){
            more.remove()
            for(const edge of trace.edges.slice(offset,offset+50)){
              dependency.append(addButton('段 '+edge.depth+' · '+edge.source+' → '+edge.target+' · '+edge.kind+
                ' · L'+edge.span.startLine,()=>{dialog.close();window.dispatchEvent(new CustomEvent('sael:source-jump',{
                  detail:{artifact:edge.artifact,hash:file.hash,span:edge.span,search:true}}))}))
            }
            offset+=50
            if(offset<trace.edges.length)dependency.append(more)
          }
          append()
          for(const frontier of trace.frontier.slice(0,20))
            dependency.append(addButton('未探索 '+frontier,()=>inspect(frontier,direction)))
        }catch(error){
          if(!current.signal.aborted&&serial===dependencyRequest)
            dependency.replaceChildren(document.createTextNode(error.message),
              addButton('閉じる',()=>{dependency.hidden=true}))
        }
      }
      const offered=new Set()
      for(const source of page.sources||[]){
        results.append(addButton('仕様原文 '+source.anchorId+' · L'+source.span.startLine,()=>{
          dialog.close()
          window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact:source.artifact,
            span:source.span,search:true,relatedIds:[page.requirementId]}}))
        }))
      }
      const bundles=new Map((page.bundles||[]).map(item=>[item.acceptanceId,item]))
      for(const ac of page.acceptance){
        const heading=document.createElement('p')
        heading.textContent=ac.id+' · '+ac.condition+' → '+ac.expected+' · '+ac.timing
        results.append(heading)
        const bundle=bundles.get(ac.id)
        if(bundle){
          const details=document.createElement('details'), summary=document.createElement('summary')
          summary.textContent='候補箇所の組合せ · '+ac.id+' · '+bundle.candidates.length+' 箇所'
          details.append(summary)
          const roleNames={condition:'条件',observable:'観測点',expected:'期待値の対象'}
          const describe=roles=>roles.map(([role,symbol])=>(roleNames[role]||role)+': '+symbol).join(' / ')
          for(const [index,candidate] of bundle.candidates.entries()){
            details.append(addButton(candidate.symbol+' · L'+candidate.span.startLine+' · '+describe(candidate.roles),
              ()=>comparison.showBundle(bundle.candidates,index)))
          }
          const note=document.createElement('p')
          const coverage=bundle.structuralCoverage
          const limitLabels={condition_unparsed:'条件未解析',expected_unparsed:'期待未解析',
            timing_unresolved:'時点の意味未確定',exceptions_unresolved:'例外未解析',
            identifier_not_searchable:'検索できない識別子',search_truncated:'検索結果を打切り',
            bundle_limit:'候補束の表示上限',no_identified_roles:'役割を抽出できず'}
          note.textContent=(coverage?'構文候補の役割 · '+coverage.found+' / '+coverage.required+' · ':'')+
            (bundle.missing.length?'候補未取得 · '+describe(bundle.missing)+' · ':'')+
            (bundle.limitations?.length?'未確認 · '+bundle.limitations.map(key=>limitLabels[key]||key).join(' / ')+' · ':'')+
            '構文上の候補です。意味・接続・時刻の一致は未確認です。'
          details.append(note);results.append(details)
        }
        const condition=(page.conditions||[]).find(c=>c.acceptanceId===ac.id)
        if(condition)results.append(conditionDetails(condition,ac.condition),outcomeDetails(condition,ac))
        if(condition&&condition.tree.kind!=='unknown'){
          const box=document.createElement('section'), output=document.createElement('div')
          const search=addButton('条件を読むRTLを探す · '+ac.id,async()=>{
            search.disabled=true;output.textContent='条件に関連する構文を検索中…'
            try{
              const query=new URLSearchParams({snapshot:dialog.dataset.snapshot,artifact:file.id,
                module:data.get('module'),requirement:page.requirementId,condition:ac.id})
              const response=await fetch('/api/v1/rtl-candidates?'+query,{signal:current.signal,
                headers:{'X-SAEL-Session':dialog.dataset.session||''}})
              if(!response.ok)throw Error('条件候補を取得できません。')
              const result=await response.json()
              if(current.signal.aborted)return
              output.replaceChildren(document.createTextNode('条件識別子 · '+(result.symbols.join(', ')||'未解析')))
              for(const group of result.pages){
                const label=document.createElement('p')
                label.textContent=(group.mode==='read'?'読取り':'制御')+' · '+group.total+' 件'+
                  (group.truncated?'（先頭20件）':'')
                output.append(label)
                for(const candidate of group.candidates){
                  output.append(addButton(candidate.symbol+' · L'+candidate.span.startLine+' · '+
                    candidate.matchedSymbols.join(', '),()=>{
                    dialog.close();window.dispatchEvent(new CustomEvent('sael:source-jump',{
                      detail:{artifact:candidate.artifact,hash:file.hash,span:candidate.span,search:true}}))
                  }))
                  output.append(addButton('並べて確認',()=>comparison.show(candidate)))
                  if(candidate.hypothesis){
                    const check=candidate.hypothesis, mapping=document.createElement('small')
                    mapping.textContent=check.assumedTarget
                      ?'仮の対応 · '+check.assumedTarget.spec+' ↔ '+check.assumedTarget.rtl+'（未承認）'
                      :'仮の対応は未判定'
                    output.append(mapping,booleanDetails([{...check,acceptanceId:ac.id}]))
                  }
                }
              }
              output.append(document.createTextNode('識別子の一致数順です。意味・階層接続・承認は未確認です。'))
            }catch(error){if(!current.signal.aborted)output.textContent=error.message}
            finally{search.disabled=false}
          })
          box.append(search,output);results.append(box)
        }
      }
      for(const group of page.groups){
        if(!offered.has(group.signal)){
          offered.add(group.signal)
          const controls=document.createElement('p')
          controls.append(document.createTextNode(group.signal+' '),
            addButton('上流を追跡',()=>inspect(group.signal,'upstream')),
            addButton('下流を追跡',()=>inspect(group.signal,'downstream')))
          results.append(controls)
        }
        if(!group.total)continue
        const heading=document.createElement('strong')
        const roles={condition:'条件',observable:'観測点',expected:'期待値の対象'}
        heading.textContent=group.signal+' · '+(group.signalRoles||[]).map(r=>roles[r]||r).join(' / ')+
          ' · '+group.mode+' · '+group.total+' 件'+(group.truncated?'（先頭5件）':'')+
          ' · '+group.acceptanceIds.join(', ')
        results.append(heading)
        for(const candidate of group.candidates){
          const b=document.createElement('button');b.type='button'
          b.textContent=candidate.symbol+' · L'+candidate.span.startLine
          b.onclick=()=>{dialog.close();window.dispatchEvent(new CustomEvent('sael:source-jump',{
            detail:{artifact:candidate.artifact,hash:file.hash,span:candidate.span,search:true}}))}
          results.append(b,addButton('並べて確認',()=>comparison.show(candidate)),rankDetails(candidate))
          if(candidate.checks?.length)results.append(booleanDetails(candidate.checks))
          else if(page.checksDeferred&&group.mode==='write'&&
            group.signalRoles.some(role=>role==='observable'||role==='expected'))
            results.append(deferredBooleanDetails(candidate,group,page.requirementId,data.get('module'),current.signal))
        }
      }
      const note=document.createElement('p')
      note.textContent='未検索の信号表記 '+page.unresolvedSignals.length+' 件。候補なしは未実装の証明ではありません。'
      results.append(note)
    }catch(error){if(!current.signal.aborted)status.textContent=error.message}
  }
  structure.onsubmit=async event=>{
    event.preventDefault()
    searchReady=false
    if(!file||structure.hidden)return
    controller?.abort()
    const current=controller=new AbortController()
    const data=new FormData(structure)
    const q=new URLSearchParams({snapshot:dialog.dataset.snapshot,artifact:file.id,
      module:data.get('module'),symbol:data.get('symbol'),mode:data.get('mode')})
    results.replaceChildren();next.disabled=prev.disabled=true;status.textContent='RTL構文を解析中…'
    try{
      const response=await fetch('/api/v1/rtl-candidates?'+q,{signal:current.signal,
        headers:{'X-SAEL-Session':dialog.dataset.session||''}})
      if(!response.ok)throw Error('RTL候補を取得できません。版とモジュールを確認してください。')
      const page=await response.json()
      if(current.signal.aborted)return
      if(page.edges){
        status.textContent=page.analysisLevel+' · 訪問信号 '+page.visited+' · 構文依存 '+page.edges.length+
          ' 件'+(page.truncated?' · 探索上限、未探索信号 '+page.frontier.length+' 件':'')+
          ' · 接続・時刻の意味は未確定'
        let offset=0
        const more=document.createElement('button');more.type='button';more.textContent='続きを表示'
        const append=()=>{
          more.remove()
          for(const edge of page.edges.slice(offset,offset+50)){
            const b=document.createElement('button');b.type='button'
            b.textContent='段 '+edge.depth+' · '+edge.source+' → '+edge.target+' · '+edge.kind+' · L'+edge.span.startLine
            b.onclick=()=>{dialog.close();window.dispatchEvent(new CustomEvent('sael:source-jump',{
              detail:{artifact:edge.artifact,hash:file.hash,span:edge.span,search:true}}))}
            results.append(b)
          }
          offset+=50
          if(offset<page.edges.length){more.onclick=append;results.append(more)}
        }
        append()
        if(page.frontier.length){
          const note=document.createElement('p')
          note.textContent='未探索の境界: '+page.frontier.slice(0,20).join(', ')
          results.append(note)
        }
        return
      }
      status.textContent=page.analysisLevel+' · 構文候補 '+page.total+' 件'+
        (page.truncated?' · 表示上限':'')+' · 意味・承認は未確認'+
        (page.diagnostics.length?' · '+page.diagnostics.join(' / '):'')
      for(const candidate of page.candidates){
        const b=document.createElement('button');b.type='button'
        b.textContent=candidate.symbol+' · L'+candidate.span.startLine+' · '+candidate.kind
        b.onclick=()=>{dialog.close();window.dispatchEvent(new CustomEvent('sael:source-jump',{
          detail:{artifact:candidate.artifact,hash:file.hash,span:candidate.span,search:true}}))}
        results.append(b,rankDetails(candidate))
      }
    }catch(error){if(!current.signal.aborted)status.textContent=error.message}
  }
  dialog.onclose=()=>{if(!dialog.open){pauseGlobal();controller?.abort()}}
  input.addEventListener('input',()=>{
    searchReady=false
    retry.hidden=true;retryAction=null
    controller?.abort()
    controller=null;cursor=null;history=null
    resumeAt=skipTo=null;pause.hidden=resume.hidden=skipFile.hidden=true
    results.replaceChildren()
    next.disabled=prev.disabled=true
    status.textContent=globalMode?'全体検索':file?.path||'検索できる原文がありません。'
  })
  dialog.querySelector('form').onsubmit=e=>{
    e.preventDefault();term=input.value;cursor=null;history=null
    if(term&&globalMode)scanGlobal()
    else if(term&&file)scan()
    else if(term)status.textContent='検索するファイルを選択してください。'
  }
  async function movePage(direction){
    const button=direction>0?next:prev,hadFocus=document.activeElement===button
    if(direction>0?!cursor:!history)return
    const position=direction>0?cursor:history.position
    if(direction>0)history=rememberSourcePage(history,pageStart)
    else history=history.previous
    const started=interaction
    const pending=(globalMode?scanGlobal:scan)(position),current=controller
    await pending
    if(!hadFocus||!dialog.open||current!==controller||current?.signal.aborted||interaction!==started)return
    const other=direction>0?prev:next
    ;(!button.disabled?button:!other.disabled?other:input).focus()
  }
  next.onclick=()=>movePage(1)
  prev.onclick=()=>movePage(-1)
  retry.onclick=async()=>{
    if(!retryAction)return
    const started=interaction,hadFocus=document.activeElement===retry
    const pending=retryAction(),current=controller
    await pending
    if(!hadFocus||!dialog.open||current!==controller||interaction!==started)return
    ;(!retry.hidden?retry:results.querySelector('button')||input).focus()
  }
  document.addEventListener('keydown',e=>{
    const shortcut=sourceSearchShortcut(e)
    if(shortcut==='global'&&!document.querySelector('dialog:modal')&&
      !e.target.closest('dialog[open]')){
      e.preventDefault();openGlobal();return
    }
    if(shortcut==='pane'&&!dialog.open){
      if(e.target.closest('dialog[open]')||document.querySelector('dialog:modal'))return
      const target=e.target.closest('#spec,#rtl,#verification')?.id||pane
      if(getFile(target)){e.preventDefault();open(target)}
    }
  })
  function rememberPane(e){
    const target=e.target.closest('#spec,#rtl,#verification')?.id
    if(target&&getFile(target))pane=target
  }
  document.addEventListener('pointerdown',rememberPane)
  document.addEventListener('focusin',rememberPane)
  for(const [id,label] of [['spec','比較元の原文'],['rtl','比較コードの原文'],['verification','検証原文']]){
    const region=document.getElementById(id)
    region.tabIndex=0
    if(!region.hasAttribute('role'))region.setAttribute('role','region')
    region.setAttribute('aria-label',label)
  }
  for(const button of document.querySelectorAll('[data-search-pane]')){
    button.onclick=()=>{
      const kind=rightKind()
      const target=button.dataset.searchPane==='right'?rightSearchPane(kind):'spec'
      if(target)open(target)
    }
  }
  return {openGlobal,setPane:target=>{pane=target},setSession:(session,snapshot)=>{dialog.dataset.session=session||'';dialog.dataset.snapshot=snapshot||''},
    openTrace:requirement=>{
      open('rtl',true)
      if(!file){dialog.close();return}
      dialog.querySelector('header strong').textContent='要求からRTL候補'
      dialog.querySelector('form').hidden=true;structure.hidden=true;trace.hidden=false
      trace.elements.requirement.value=requirement
      trace.elements.module.focus()
    },open:(target,term='')=>{
    const forceRtl=!!term&&target==='rtl'
    open(target,forceRtl)
    if(forceRtl||term&&usesRtlFilePicker(target,file,rightKind())){
      initRtlCatalog()
      rtlFiles.hidden=false;filter.value=''
      if(!file&&rtlCatalog.length===1)file=rtlCatalog[0]
      fillRtlFiles();dialog.querySelector('form').hidden=false;structure.hidden=true
      input.value=term
      if(file)dialog.querySelector('form').requestSubmit()
      else if(worker)pendingRtlTerm=term
      else status.textContent='検索する RTL ファイルを選択してください。'
    }else if(term&&file){input.value=term;dialog.querySelector('form').requestSubmit()}
  }}
}
