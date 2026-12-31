import {request as fetch} from '../../services/connection.mjs'
import {taskPicker,taskPageWindow,buildTaskCatalogs} from './task-catalog.mjs'
import {manualAiReview,manualQuestionBundle} from './manual-ai-review.mjs'
export function setupTaskRunner(snapshot, getCurrent, reviewCandidate){
  const button=document.getElementById('ai-open')
  const dialog=document.createElement('dialog')
  dialog.id='task-dialog'
  dialog.setAttribute('aria-label','AI設計候補の処理')
  dialog.innerHTML=`
    <div class="task-head"><strong>AI候補を作成</strong><button data-close>閉じる</button></div>
    <div class="task-fields">
      <label>タスク <select data-kind><option value="propose_rtl_links">RTLリンク候補</option><option value="propose_pattern">検証パタン候補</option><option value="propose_checkpoint_links">checkpointと検証コードを接続</option><option value="extract_requirement">仕様から要求候補</option><option value="review_conflict">RTLリンクの独立反証レビュー</option><option value="review_change_impact">直近snapshot差分の影響レビュー</option></select></label>
      <label data-artifact-label>対象ファイル <select data-artifact></select></label>
      <label data-pattern-label hidden>対象VerificationPattern <select data-pattern></select></label>
      <label data-trace-label hidden>レビュー対象リンク <select data-trace></select></label>
      <label class="task-remote"><input type="checkbox" data-external> 機密区分と送信条件を確認し、外部providerの使用を許可</label>
      <button data-plan>範囲と割当をプレビュー</button>
      <button data-plan-cancel hidden>計画をキャンセル</button>
    </div>
    <div data-summary role="status">実行する要求を選択してからプレビューしてください。</div>
    <div data-assignments></div>
    <div class="task-actions"><button data-run hidden>明示確認して実行</button><button data-cancel hidden>現在の割当後にキャンセル</button></div>
    <div data-candidates></div>`
  document.body.append(dialog)
  dialog.append(manualQuestionBundle(snapshot,getCurrent),manualAiReview(snapshot,getCurrent,()=>dialog.close()))
  const el=key=>dialog.querySelector('[data-'+key+']')
  const summary=el('summary'), assignments=el('assignments'), candidates=el('candidates')
  const artifact=el('artifact'), traceSelect=el('trace'), external=el('external'), run=el('run'), cancel=el('cancel')
  const patternSelect=el('pattern')
  const artifactPicker=taskPicker(artifact), patternPicker=taskPicker(patternSelect), tracePicker=taskPicker(traceSelect)
  let catalogs=null, catalogJob=null
  function initializeCatalogs(){
    if(catalogs)return Promise.resolve()
    if(!catalogJob)catalogJob=buildTaskCatalogs(snapshot.records,snapshot.profileId).then(result=>{
      catalogs=result
      for(const [picker,key] of [[patternPicker,'pattern'],[tracePicker,'trace']]){
        if(key==='trace'&&snapshot.windowed){
          tracePicker.setRemote(async (query,start,signal)=>{
            const params=new URLSearchParams({q:query.trim().slice(0,128),state:'all',relation:'implemented_by',start:String(start),size:'50'})
            const response=await fetch('/api/browse/'+snapshot.snapshotId+'/review-traces?'+params,{signal})
            if(!response.ok)throw Error('レビューリンクを取得できません。')
            const page=await response.json()
            return {rows:page.items.map(item=>({id:item.id,label:item.id+' · '+item.from.id+' → '+item.to.id})),
              next:start+page.items.length<page.total?start+page.items.length:null}
          },{initial:true})
          continue
        }
        const {rows,byId}=catalogs[key]
        picker.set(rows,{initial:true,lookup:byId})
      }
      el('kind').onchange()
    }).finally(()=>{catalogJob=null})
    return catalogJob
  }
  let plan=null, proposalRows=[], proposalOffset=0, generation=0, taskKind='propose_rtl_links', rtlUnprocessedCount=0
  let patternCoverage=null, coverageOffset=0, unresolvedOffset=0
  let patternBatchStart=0
  let activeJobId=null, activeJobState=null, rtlRetryable=false, patternRetryable=false
  const canRetryRtl=job=>job.state==='completed'&&job.data?.status==='incomplete_search'&&job.completedUnits<job.totalUnits
  const canRetryPattern=canRetryRtl
  const patternProgressText=job=>{
    const data=job.data||{},parts=[`${job.completedUnits}/${job.totalUnits} 割当完了`]
    if(data.remainingAssignmentCount>0)parts.push(`残件 ${data.remainingAssignmentCount} 割当`)
    if(data.duplicateCandidateCount>0)parts.push(`重複候補 ${data.duplicateCandidateCount} 件は除外`)
    return parts.join(' · ')
  }
  let planningJob=null
  // Task kinds whose jobs can be canceled at an assignment boundary and resumed from a checkpoint.
  const resumableKinds=new Set(['propose_rtl_links','propose_pattern'])
  const resumablePath=kind=>kind==='propose_pattern'?'patterns':'rtl'
  const planningKind=()=>taskKind==='extract_requirement'?'requirements':taskKind==='propose_pattern'?'patterns':'rtl'
  el('plan-cancel').onclick=async()=>{
    if(!planningJob)return
    el('plan-cancel').disabled=true
    try{
      const response=await fetch(`/api/v1/tasks/${planningKind()}/plan-jobs/${encodeURIComponent(planningJob)}/cancel`,{
        method:'POST',headers:header(),body:JSON.stringify({snapshotId:snapshot.snapshotId})})
      if(!response.ok)throw Error('計画のキャンセルを要求できません。')
      message('計画の停止を要求しました。')
    }catch(error){message(error.message);el('plan-cancel').disabled=false}
  }
  const recoveryKeyFor=kind=>`sael:last-${kind==='propose_pattern'?'pattern':'rtl'}-job:${snapshot.projectId}:${snapshot.profileId}`
  const recoveryKey=recoveryKeyFor('propose_rtl_links')
  let candidatesStale=false, candidatesComplete=false, candidateSignature=''
  let resultPage=null, resultRequest=0
  const resultCursors=new Map()
  const candidateDrafts=new Map()
  function rememberDraft(key,reason,confirmed,update){
    const saved=candidateDrafts.get(key)
    if(saved){reason.value=saved.reason;confirmed.checked=saved.confirmed;update()}
    const remember=()=>candidateDrafts.set(key,{reason:reason.value,confirmed:confirmed.checked})
    reason.addEventListener('input',remember);confirmed.addEventListener('change',remember)
  }
  function message(value){summary.textContent=value}
  function header(){return {'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'',
    'X-SAEL-Confirm':'yes'}}
  function reset(){generation++;resultPage=null;resultRequest++;resultCursors.clear();plan=null;proposalRows=[];proposalOffset=0;rtlUnprocessedCount=0;patternCoverage=null;coverageOffset=0;unresolvedOffset=0;activeJobId=null;activeJobState=null;rtlRetryable=false;patternRetryable=false;
    candidateDrafts.clear()
    candidatesStale=false;candidatesComplete=false;candidateSignature=''
    assignments.replaceChildren();candidates.replaceChildren();
    run.hidden=true;run.disabled=false;cancel.hidden=true;cancel.disabled=false}
  function renderPlan(data){
    const detail=document.createElement('p')
    detail.textContent='状態 '+data.status+' · '+data.coveredBytes.toLocaleString()+' / '+
      data.sourceBytes.toLocaleString()+' bytes · '+data.strategy+(data.complete?' · 全範囲':' · 未調査範囲あり')+
      ' · context '+data.contextBytes.toLocaleString()+' bytes'+
      (data.unprocessedRangeCount?' · 未割当 '+data.unprocessedRangeCount+' 範囲':'')
    if(data.unplannedRequirementIds?.length)detail.textContent+=' · 適用義務なし '+data.unplannedRequirementIds.join(', ')
    assignments.replaceChildren(detail)
    if(data.requestBudget){
      const budget=data.requestBudget, note=document.createElement('p')
      note.textContent='呼出し予算 · 予約済み '+budget.reserved.toLocaleString()+
        ' · 残り '+(budget.remaining===null?'上限なし':budget.remaining.toLocaleString())+
        ' · 割当 '+budget.plannedAssignments.toLocaleString()+
        ' · 最大予約数 '+(budget.maximumReservations===null?'未確定':budget.maximumReservations.toLocaleString())
      if(budget.outputTokens){
        const t=budget.outputTokens
        note.textContent+=' · 出力トークン予約 '+t.reserved.toLocaleString()+'/'+t.limit.toLocaleString()+
          (t.unknown?'（過去の予約量不明）':'')
      }
      if(budget.remaining!==null&&budget.maximumReservations!==null&&budget.maximumReservations>budget.remaining){
        note.textContent+=' · 上限に達すると未処理割当を保持して停止します'
      }
      assignments.append(note)
    }
    if(taskKind==='propose_rtl_links'&&data.providerLoads?.length){
      const section=document.createElement('section'), title=document.createElement('strong')
      title.textContent='プロバイダー別の割当';section.append(title)
      const table=document.createElement('table'), head=document.createElement('tr')
      for(const label of ['Provider / Model','割当','範囲','RTL bytes','文脈 bytes']){
        const cell=document.createElement('th');cell.scope='col';cell.textContent=label;head.append(cell)
      }
      table.append(head)
      for(const load of data.providerLoads){
        const row=document.createElement('tr')
        for(const value of [load.providerId+' / '+load.modelId,load.assignmentCount,load.rangeCount,
          load.sourceBytes,load.contextBytes]){
          const cell=document.createElement('td')
          cell.textContent=typeof value==='number'?value.toLocaleString():value;row.append(cell)
        }
        table.append(row)
      }
      const note=document.createElement('small')
      note.textContent='文脈 bytes は各割当の共通入力を含みます。送信前のJSON化サイズとは異なります。'
      section.append(table,note);assignments.append(section)
    }
    if(taskKind==='propose_rtl_links'&&data.artifactProviderLoads?.length){
      const section=document.createElement('details'), summary=document.createElement('summary')
      summary.textContent='ファイル別の割当';section.append(summary)
      const select=document.createElement('select'), label=document.createElement('label')
      label.textContent='RTLファイル ';label.append(select);section.append(label)
      const output=document.createElement('div'), loads=data.artifactProviderLoads
      for(const file of loads){
        const option=document.createElement('option');option.value=file.artifactId
        option.textContent=catalogs.rtl.byId.get(file.artifactId)?.label||file.artifactId;select.append(option)
      }
      function showFile(){
        const file=loads.find(item=>item.artifactId===select.value)
        output.replaceChildren()
        if(!file)return
        for(const load of file.providers){
          const line=document.createElement('p')
          line.textContent=`${load.providerId} / ${load.modelId} · ${load.sourceBytes.toLocaleString()} bytes · ${load.rangeCount.toLocaleString()} 範囲`
          output.append(line)
        }
        if(file.unprocessedBytes){
          const line=document.createElement('p');line.textContent=`未割当 ${file.unprocessedBytes.toLocaleString()} bytes`;output.append(line)
        }
      }
      select.onchange=showFile;showFile();section.append(output);assignments.append(section)
    }
    if(data.unprocessedRangeCount){
      const inspect=document.createElement('button'), ranges=document.createElement('section')
      inspect.textContent='未割当範囲を表示'
      async function load(offset){
        inspect.disabled=true
        try{
          const response=await fetch(`/api/v1/tasks/${planningKind()}/plans/${encodeURIComponent(data.taskId)}?snapshot=${encodeURIComponent(data.snapshotId)}&unprocessed=1&start=${offset}&size=50`,
            {headers:{'X-SAEL-Session':snapshot.session||''}})
          const result=await response.json()
          if(!response.ok)throw Error(result.message||'未割当範囲を取得できません。')
          if(plan?.taskId!==data.taskId)return
          ranges.replaceChildren()
          for(const r of result.data.items){
            const line=document.createElement('small')
            line.textContent=`${r.artifactId} · ${r.rangeId} · bytes ${r.startByte}–${r.endByte}`
            ranges.append(line)
          }
          for(const [label,next,disabled] of [['前へ',Math.max(0,offset-50),offset===0],['次へ',offset+50,offset+50>=result.data.total]]){
            const button=document.createElement('button')
            button.textContent=label;button.disabled=disabled;button.onclick=()=>load(next);ranges.append(button)
          }
        }catch(error){ranges.textContent=error.message}
        finally{inspect.disabled=false}
      }
      inspect.onclick=()=>load(0)
      assignments.append(inspect,ranges)
    }
    if(taskKind==='propose_rtl_links'&&data.artifactIds?.length>1){
      const files=document.createElement('p')
      const paths=catalogs.rtl.byId
      files.textContent=`横断調査 ${data.artifactIds.length} files · ${data.artifactIds.map(id=>paths.get(id)?.label||id).join(', ')}`
      assignments.append(files)
    }
    if(taskKind==='review_change_impact'){
      const changed=document.createElement('p')
      changed.textContent=`baseline ${data.baselineSnapshotId.slice(0,12)} → current ${data.snapshotId.slice(0,12)} · changed sources ${data.changedArtifacts.map(item=>item.path).join(', ')||'なし（要求・パタン等の記録変更）'} · evidence ${data.evidenceArtifactCount} files · linked traces ${data.impactedTraceCount}`
      assignments.append(changed)
      for(const limitation of (data.limitations||[])){const note=document.createElement('small');note.textContent=limitation;assignments.append(note)}
    }
    const list=document.createElement('section')
    assignments.append(list)
    function showPage(items,start,total){
      list.replaceChildren()
      for(const [offset,item] of items.entries()){
        const index=item.index??start+offset
        const row=document.createElement('article')
        row.textContent=`${index+1}. ${item.providerId} / ${item.modelId} · ${item.contextBytes.toLocaleString()} bytes · ${item.rangeCount??item.ranges.length} 範囲`+
          (item.executionAvailable?' · 実行可能':' · adapter未登録')
        if(data.assignmentCount!==undefined){
          const inspect=document.createElement('button');inspect.textContent='範囲を表示'
          const ranges=document.createElement('div')
          async function loadRanges(offset){
            inspect.disabled=true
            try{
              const response=await fetch(`/api/v1/tasks/${planningKind()}/plans/${encodeURIComponent(data.taskId)}?snapshot=${encodeURIComponent(data.snapshotId)}&assignment=${index}&start=${offset}&size=50`,
                {headers:{'X-SAEL-Session':snapshot.session||''}})
              const result=await response.json()
              if(!response.ok)throw Error(result.message||'範囲を取得できません。')
              if(plan?.taskId!==data.taskId)return
              ranges.replaceChildren()
              for(const range of result.data.items){
                const line=document.createElement('small')
                line.textContent=`${range.artifactId} · ${range.rangeId} · bytes ${range.startByte}–${range.endByte}`
                ranges.append(line)
              }
              for(const [label,next,disabled] of [['前へ',Math.max(0,offset-50),offset===0],['次へ',offset+50,offset+50>=result.data.total]]){
                const b=document.createElement('button');b.textContent=label;b.disabled=disabled
                b.onclick=()=>loadRanges(next);ranges.append(b)
              }
            }catch(error){ranges.textContent=error.message}
            finally{inspect.disabled=false}
          }
          inspect.onclick=()=>loadRanges(0)
          row.append(inspect,ranges)
        }
        list.append(row)
      }
      if(total>items.length){
        const nav=document.createElement('nav')
        for(const [label,offset,disabled] of [['前へ',Math.max(0,start-50),start===0],['次へ',start+50,start+50>=total]]){
          const button=document.createElement('button');button.textContent=label;button.disabled=disabled
          button.onclick=async()=>{
            button.disabled=true
            try{
              const response=await fetch(`/api/v1/tasks/${planningKind()}/plans/${encodeURIComponent(data.taskId)}?snapshot=${encodeURIComponent(data.snapshotId)}&start=${offset}&size=50`,
                {headers:{'X-SAEL-Session':snapshot.session||''}})
              const result=await response.json()
              if(!response.ok)throw Error(result.message||'割当を取得できません。')
              if(plan?.taskId===data.taskId)showPage(result.data.items,result.data.start,result.data.total)
            }catch(error){message(error.message);button.disabled=false}
          }
          nav.append(button)
        }
        list.append(nav)
      }
    }
    showPage(data.assignments,0,data.assignmentCount??data.assignments.length)
    for(const diagnostic of data.diagnostics) {
      const row=document.createElement('p');row.textContent=diagnostic;assignments.append(row)
    }
    const remote=data.hasRemote??data.assignments.some(item=>!item.isLocal)
    if(remote) {
      const consent=document.createElement('p')
      consent.textContent='外部送信対象: '+(data.providerIds??[...new Set(data.assignments.filter(item=>!item.isLocal).map(item=>item.providerId))]).join(', ')+
        (taskKind==='propose_pattern'?'。選択した要求と検証義務の文脈を送信します。':taskKind==='review_conflict'?'。対象要求の原文とリンク範囲のRTLを送信します（作者の根拠文は含みません）。':taskKind==='review_change_impact'?'。直近snapshotのhash・関連graph・現行ソースのbounded範囲を送信します。旧ソース本文は含みません。':taskKind==='extract_requirement'?'。選択した仕様の割当byte範囲を送信します。':'。割当されたRTL範囲と要求コンテキストを送信します。')
      assignments.append(consent)
    }
    run.hidden=!(data.canExecute??(data.assignments.length&&!data.assignments.some(item=>!item.executionAvailable)))
    run.textContent=remote?'外部送信を確認して実行':'確認して実行'
    if(!data.assignments.length)message('実行できる割当がありません。provider設定と送信条件を確認してください。')
    else if(run.hidden)message('計画は作成されましたが、対応adapterが登録されていません。')
    else message('計画を確認してください。実行すると割当データをproviderへ渡します。')
  }
  async function loadResultPage(kind,start,focusAction=null){
    const jobId=activeJobId, snapshotId=plan?.snapshotId, request=++resultRequest
    try{
      const cursor=resultCursors.get(kind+':'+start)
      const response=await fetch(`/api/v1/tasks/rtl/jobs/${encodeURIComponent(jobId)}/results?snapshot=${encodeURIComponent(snapshotId)}&kind=${kind}&start=${start}&size=20`+
        (cursor?'&cursor='+encodeURIComponent(cursor):''),
        {headers:{'X-SAEL-Session':snapshot.session||''}})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'候補を取得できません。')
      if(request!==resultRequest||jobId!==activeJobId)return
      if(result.data.nextCursor)resultCursors.set(kind+':'+(start+20),result.data.nextCursor)
      resultPage={kind,...result.data};renderCandidates()
      if(focusAction&&dialog.open){
        const target=candidates.querySelector(`[data-result-action="${focusAction}"]:not(:disabled)`)||
          candidates.querySelector('[data-result-heading]')
        target?.focus()
      }
    }catch(error){if(request===resultRequest)message(error.message)}
  }
  function renderCandidates(){
    candidates.replaceChildren()
    if(['propose_rtl_links','extract_requirement'].includes(taskKind)&&activeJobId&&rtlUnprocessedCount){
      const jobId=activeJobId, snapshotId=plan?.snapshotId||snapshot.snapshotId
      const rangeKind=taskKind==='extract_requirement'?'requirements':'rtl'
      const section=document.createElement('details'), heading=document.createElement('summary')
      heading.textContent=`未処理範囲 ${rtlUnprocessedCount.toLocaleString()} 件`
      const body=document.createElement('div');section.append(heading,body);candidates.append(section)
      let loaded=false, loading=false
      async function page(start){
        if(loading)return
        loading=true
        body.textContent='取得中…'
        try{
          const response=await fetch(`/api/v1/tasks/${rangeKind}/jobs/${encodeURIComponent(jobId)}/ranges?snapshot=${encodeURIComponent(snapshotId)}&start=${start}&size=50`,
            {headers:{'X-SAEL-Session':snapshot.session||''}})
          const result=await response.json()
          if(!response.ok)throw Error(result.message||'未処理範囲を取得できません。')
          if(jobId!==activeJobId||!section.isConnected)return
          loaded=true
          body.replaceChildren()
          for(const r of result.data.items){
            const line=document.createElement('small')
            line.textContent=`${r.artifactId} · ${r.rangeId} · bytes ${r.startByte}–${r.endByte}`+
              (r.startLine?` · L${r.startLine}–${r.endLine}`:'')
            body.append(line)
          }
          for(const [label,offset,disabled] of [['前へ',Math.max(0,start-50),start===0],['次へ',start+50,start+50>=result.data.total]]){
            const button=document.createElement('button');button.textContent=label;button.disabled=disabled
            button.onclick=()=>page(offset);body.append(button)
          }
        }catch(error){
          body.textContent=error.message
          const retry=document.createElement('button');retry.textContent='再試行';retry.onclick=()=>page(start);body.append(retry)
        }finally{loading=false}
      }
      section.ontoggle=()=>{if(section.open&&!loaded)page(0)}
    }
    if(resultPage&&taskKind==='propose_rtl_links'){
      const {kind,start,total,items}=resultPage
      const controls=document.createElement('div')
      for(const [id,label,targetKind,offset,disabled] of [
        ['proposals','候補','proposals',0,kind==='proposals'],
        ['unresolved','未解決','unresolved',0,kind==='unresolved'],
        ['previous','前へ',kind,Math.max(0,start-20),start===0],
        ['next','次へ',kind,start+20,start+20>=total]]){
        const button=document.createElement('button');button.textContent=label;button.disabled=disabled
        button.dataset.resultAction=id
        button.onclick=()=>loadResultPage(targetKind,offset,id)
        controls.append(button)
      }
      candidates.append(controls)
      const heading=document.createElement('strong')
      heading.dataset.resultHeading='';heading.tabIndex=-1
      heading.setAttribute('aria-live','polite')
      heading.textContent=`${kind==='proposals'?'候補':'未解決'} ${total.toLocaleString()} 件 · ${total?start+1:0}–${Math.min(start+20,total)}`
      candidates.append(heading)
      for(const item of items){
        const row=document.createElement('article'), label=document.createElement('strong')
        label.textContent=kind==='proposals'?(item.title||item.id):item.requirementId
        row.append(label)
        if(kind==='proposals'){
          const rationale=document.createElement('p'), location=document.createElement('small')
          rationale.textContent=item.rationale||'説明なし'
          const span=item.extensions?.newAnchors?.[0]?.snapshot?.span
          location.textContent=[item.from?.id,item.to?.id,item.role,
            span?`L${span.startLine}–${span.endLine}`:null].filter(Boolean).join(' · ')
          const inspect=document.createElement('button');inspect.textContent='根拠を確認してレビュー'
          inspect.disabled=!candidatesComplete||candidatesStale
          inspect.onclick=async()=>{dialog.close();await reviewCandidate(item)}
          row.append(rationale,location,inspect)
        }else{const reason=document.createElement('p');reason.textContent=item.reason;row.append(reason)}
        candidates.append(row)
      }
      return
    }
    const pageSize=20
    const pageWindow=taskPageWindow(proposalRows.length,proposalOffset,pageSize)
    proposalOffset=pageWindow.start
    const page=proposalRows.slice(pageWindow.start,pageWindow.end)
    function candidatePages(){
      if(proposalRows.length<=pageSize)return
      const nav=document.createElement('div');nav.className='task-pages'
      const prev=document.createElement('button'), next=document.createElement('button')
      prev.textContent='前へ';next.textContent='次へ'
      prev.disabled=proposalOffset===0;next.disabled=proposalOffset+pageSize>=proposalRows.length
      prev.onclick=()=>{proposalOffset=Math.max(0,proposalOffset-pageSize);renderCandidates()}
      next.onclick=()=>{proposalOffset+=pageSize;renderCandidates()}
      nav.append(prev,next);candidates.append(nav)
    }
    const pageLabel=()=>`${proposalOffset+1}–${Math.min(proposalOffset+pageSize,proposalRows.length)}`
    if(taskKind==='propose_pattern'&&patternCoverage){
      const section=document.createElement('section'), label=document.createElement('strong')
      label.textContent=`この範囲の義務の候補被覆 ${patternCoverage.covered} / ${patternCoverage.total}`
      section.append(label)
      if(patternCoverage.nextBatchStart!=null){
        const next=document.createElement('button')
        next.textContent=`次の義務範囲を計画 (${patternCoverage.nextBatchStart} / ${patternCoverage.totalBatches} batches 処理済み)`
        next.onclick=()=>{
          if(!window.confirm('現在の候補を確認しましたか？ 次の計画でこの画面の候補表示を置き換えます。'))return
          patternBatchStart=patternCoverage.nextBatchStart
          el('plan').click()
        }
        section.append(next)
      }
      if(patternCoverage.unplannedRequirementIds?.length){
        const note=document.createElement('p')
        note.textContent='適用義務なし: '+patternCoverage.unplannedRequirementIds.join(', ')
        section.append(note)
      }
      const missing=patternCoverage.uncoveredObligationIds||[]
      if(missing.length){
        const details=document.createElement('details'), summary=document.createElement('summary')
        summary.textContent=`未被覆の義務 ${missing.length} 件`
        details.append(summary)
        for(const id of missing.slice(coverageOffset,coverageOffset+50)){
          const row=document.createElement('div');row.textContent=id;details.append(row)
        }
        if(missing.length>50){
          const prev=document.createElement('button'), next=document.createElement('button')
          prev.textContent='前へ';next.textContent='次へ'
          prev.disabled=coverageOffset===0;next.disabled=coverageOffset+50>=missing.length
          prev.onclick=()=>{coverageOffset-=50;renderCandidates();candidates.querySelector('details').open=true}
          next.onclick=()=>{coverageOffset+=50;renderCandidates();candidates.querySelector('details').open=true}
          details.append(prev,next)
        }
        section.append(details)
      }
      candidates.append(section)
    }
    if(!proposalRows.length&&taskKind!=='propose_checkpoint_links')return
    if(taskKind==='review_conflict'){
      const heading=document.createElement('strong');heading.textContent=`独立レビュー ${proposalRows.length} 件 · ${pageLabel()} · 合意しても承認にはなりません`;candidates.append(heading)
      for(const result of page){
        const card=document.createElement('article')
        const title=document.createElement('strong');title.textContent=`${result.targetId} · ${result.verdict==='contradicted'?'反証あり':result.verdict==='supported'?'現入力で支持':'判断材料不足'}`
        const summary=document.createElement('p');summary.textContent=result.summary
        card.append(title,summary)
        const dock=document.createElement('button');dock.textContent='比較画面に表示'
        dock.onclick=()=>{
          window.dispatchEvent(new CustomEvent('sael:ai-review',{detail:result}))
          dialog.close()
        }
        card.append(dock)
        for(const finding of result.findings){
          const detail=document.createElement('p');detail.textContent=`${finding.severity} / ${finding.category}: ${finding.issue} · 影響: ${finding.impact}`
          const quote=document.createElement('blockquote');quote.textContent=`${finding.sourceKind==='rtl'?'RTL':'仕様'} L${finding.span.startLine}–${finding.span.endLine}: ${finding.quote}`
          card.append(quote,detail)
        }
        if(result.limitations.length){const limited=document.createElement('small');limited.textContent='制約: '+result.limitations.join(' / ');card.append(limited)}
        candidates.append(card)
      }
      candidatePages();return
    }
    if(taskKind==='review_change_impact'){
      const heading=document.createElement('strong');heading.textContent=`変更影響レビュー ${proposalRows.length} 件 · ${pageLabel()} · 助言のみ`;candidates.append(heading)
      for(const result of page){
        const card=document.createElement('article'), title=document.createElement('strong'), summary=document.createElement('p')
        title.textContent=`baseline ${result.baselineSnapshotId.slice(0,12)} → current ${result.snapshotId.slice(0,12)} · ${result.status}`
        summary.textContent=result.summary;card.append(title,summary)
        if(result.sourceCoverage){
          const coverage=document.createElement('small')
          coverage.textContent='調査範囲: '+Object.entries(result.sourceCoverage).map(([id,item])=>
            `${id} ${item.coveredBytes.toLocaleString()}/${item.sourceBytes.toLocaleString()} bytes${item.complete?'':'（未調査範囲あり）'}`).join(' · ')
          card.append(coverage)
        }
        for(const finding of result.findings){
          const row=document.createElement('article'), quote=document.createElement('blockquote'), concern=document.createElement('p'), checks=document.createElement('small'), jump=document.createElement('button')
          quote.textContent=`${finding.artifactId} ${finding.rangeId} · L${finding.span.startLine}–${finding.span.endLine}: ${finding.quote}`
          concern.textContent=`${finding.risk}: ${finding.concern} · 関連: ${finding.relatedIds.join(', ')}`
          checks.textContent='再確認候補: '+finding.recommendedChecks.join(' / ')
          jump.textContent='根拠を左右比較で開く';jump.onclick=()=>{
            if(dialog.open)dialog.close()
            window.dispatchEvent(new CustomEvent('sael:source-jump',{
              detail:{artifact:finding.artifactId,span:finding.span,relatedIds:finding.relatedIds}}))
          }
          row.append(quote,concern,checks,jump);card.append(row)
        }
        if(result.limitations?.length){const note=document.createElement('small');note.textContent='制約: '+result.limitations.join(' / ');card.append(note)}
        candidates.append(card)
      }
      candidatePages();return
    }
    if(taskKind==='propose_checkpoint_links'){
      const heading=document.createElement('strong');heading.textContent=`checkpoint Trace候補 ${proposalRows.length} 件 · ${pageLabel()} · 保存には根拠確認が必要`;candidates.append(heading)
      for(const record of page){
        const row=document.createElement('article'), title=document.createElement('strong'), body=document.createElement('p')
        title.textContent=record.title;body.textContent=`${record.from.fieldId} · ${record.relation} · ${record.role} · ${record.rationale}`
        const anchor=record.extensions?.newAnchors?.[0], span=anchor?.snapshot?.span, location=document.createElement('blockquote')
        location.textContent=span?`${record.to.id} · L${span.startLine}–${span.endLine} · ${span.startColumn}–${span.endColumn}`:record.to.id
        const quote=document.createElement('blockquote');quote.textContent=record.extensions?.sourceQuote||''
        const reason=document.createElement('input');reason.type='text';reason.maxLength=2000;reason.placeholder='リンク根拠を確認した理由（必須）'
        const label=document.createElement('label'), confirmed=document.createElement('input');confirmed.type='checkbox'
        label.append(confirmed,document.createTextNode('checkpointと引用コードの対応を確認した'))
        const save=document.createElement('button');save.textContent='未承認Traceドラフトとして保存';save.disabled=true
        const update=()=>{save.disabled=!candidatesComplete||candidatesStale||!confirmed.checked||!reason.value.trim()}
        confirmed.onchange=update;reason.oninput=update
        rememberDraft('checkpoint:'+record.id,reason,confirmed,update)
        save.onclick=async()=>{save.disabled=true;try{
          const response=await fetch('/api/v1/tasks/checkpoints/save',{method:'POST',headers:header(),
            body:JSON.stringify({taskId:plan.taskId,snapshotId:plan.snapshotId,traceId:record.id,reason:reason.value.trim()})})
          const result=await response.json();if(!response.ok)throw Error(result.message||'Traceドラフトを保存できません。')
          candidatesStale=true;message(`未承認Trace ${record.id} を保存しました。比較画面を更新してください。`)
          window.dispatchEvent(new Event('sael:draft-saved'))
        }catch(error){message(error.message||'Traceドラフトを保存できません。');update()}}
        row.append(title,body,location,quote,reason,label,save);candidates.append(row)
      }
      const unresolved=plan?.unresolved||[]
      const unresolvedPage=taskPageWindow(unresolved.length,unresolvedOffset,pageSize)
      unresolvedOffset=unresolvedPage.start
      if(unresolved.length){
        const heading=document.createElement('strong');heading.textContent=`未解決 ${unresolved.length} 件`;candidates.append(heading)
        for(const item of unresolved.slice(unresolvedOffset,unresolvedOffset+pageSize)){
          const p=document.createElement('p');p.textContent=`未解決 ${item.checkpointId}: ${item.reason}`;candidates.append(p)
        }
        if(unresolved.length>pageSize){
          const nav=document.createElement('div');nav.className='task-pages'
          const prev=document.createElement('button'), next=document.createElement('button')
          prev.textContent='前へ';next.textContent='次へ';prev.disabled=unresolvedOffset===0;next.disabled=unresolvedOffset+pageSize>=unresolved.length
          prev.onclick=()=>{unresolvedOffset-=pageSize;renderCandidates()}
          next.onclick=()=>{unresolvedOffset+=pageSize;renderCandidates()}
          nav.append(prev,next);candidates.append(nav)
        }
      }
      candidatePages();return
    }
    if(taskKind==='extract_requirement'&&plan?.unresolved?.length){
      const details=document.createElement('details'), summary=document.createElement('summary')
      summary.textContent=`未解決 ${plan.unresolved.length} 件`;details.append(summary)
      for(const item of plan.unresolved.slice(unresolvedOffset,unresolvedOffset+pageSize)){
        const line=document.createElement('p');line.textContent=`${item.rangeId}: ${item.reason}`;details.append(line)
      }
      for(const [label,delta,disabled] of [['前へ',-pageSize,unresolvedOffset===0],['次へ',pageSize,unresolvedOffset+pageSize>=plan.unresolved.length]]){
        const button=document.createElement('button');button.textContent=label;button.disabled=disabled
        button.onclick=()=>{unresolvedOffset+=delta;renderCandidates();candidates.querySelector('details')?.setAttribute('open','')};details.append(button)
      }
      candidates.append(details)
    }
    const title=document.createElement('strong')
    title.textContent=`${candidatesComplete?'候補':'途中候補'} ${proposalRows.length} 件 · ${proposalOffset+1}–${Math.min(proposalOffset+20,proposalRows.length)}`
    candidates.append(title)
    for(const value of proposalRows.slice(proposalOffset,proposalOffset+20)){
      const record=taskKind==='extract_requirement'?value.record:value
      const row=document.createElement('article')
      const title=document.createElement('strong');title.textContent=record.title
      if(taskKind==='extract_requirement'){
        const statement=document.createElement('p');statement.textContent=record.statement
        const quote=document.createElement('blockquote');quote.textContent=value.quote
        const detail=document.createElement('small');detail.textContent=`${value.rangeId} · L${value.span.startLine}–${value.span.endLine} · ${record.verificationScope}`
        const reason=document.createElement('input');reason.type='text';reason.maxLength=2000;reason.placeholder='引用と要求内容を確認した理由（必須）'
        reason.setAttribute('aria-label','要求ドラフト保存理由')
        const label=document.createElement('label');label.style.display='block'
        const confirmed=document.createElement('input');confirmed.type='checkbox'
        label.append(confirmed,document.createTextNode(' 引用が仕様根拠として適切であることを確認した'))
        const save=document.createElement('button');save.textContent='未承認要求ドラフトとして保存';save.disabled=true
        const update=()=>{save.disabled=!candidatesComplete||candidatesStale||!confirmed.checked||!reason.value.trim()}
        confirmed.onchange=update;reason.oninput=update
        rememberDraft('requirement:'+record.id,reason,confirmed,update)
        save.onclick=async()=>{save.disabled=true;try{
          const response=await fetch('/api/v1/tasks/requirements/save',{method:'POST',headers:header(),
            body:JSON.stringify({taskId:plan.taskId,snapshotId:plan.snapshotId,requirementId:record.id,reason:reason.value.trim()})})
          const result=await response.json();if(!response.ok)throw Error(result.message||'ドラフトを保存できません。')
          candidatesStale=true;message(`未承認要求 ${record.id} を保存しました。比較画面を更新してください。`)
          window.dispatchEvent(new Event('sael:draft-saved'))
        }catch(error){message(error.message||'ドラフトを保存できません。');update()}}
        row.append(title,statement,detail,quote,reason,label,save);candidates.append(row);continue
      }
      const body=document.createElement('p');body.textContent=taskKind==='propose_pattern'?
        (record.description||'説明なし'):(record.rationale||'説明なし')
      if(taskKind==='propose_pattern'){
        const detail=document.createElement('small')
        detail.textContent=`${record.requirements.length} 要求 · ${record.expected.length} checkpoint · ${record.method}`
        const reason=document.createElement('input');reason.type='text';reason.maxLength=2000
        reason.placeholder='仕様根拠を確認した理由（必須）';reason.setAttribute('aria-label','ドラフト保存理由')
        reason.style.cssText='display:block;width:min(100%,520px);margin-top:8px;padding:7px;background:var(--panel);color:var(--text);border:1px solid var(--line);border-radius:5px'
        const label=document.createElement('label');label.style.display='block'
        const confirmed=document.createElement('input');confirmed.type='checkbox'
        label.append(confirmed,document.createTextNode(' 要求・義務と期待結果の根拠を確認した'))
        const save=document.createElement('button');save.textContent='未承認ドラフトとして保存';save.disabled=true
        const update=()=>{save.disabled=!candidatesComplete||candidatesStale||!confirmed.checked||!reason.value.trim()}
        confirmed.onchange=update;reason.oninput=update
        rememberDraft('pattern:'+record.id,reason,confirmed,update)
        save.onclick=async()=>{
          save.disabled=true
          try{
            const response=await fetch('/api/v1/tasks/patterns/save',{method:'POST',headers:header(),
              body:JSON.stringify({taskId:plan.taskId,snapshotId:plan.snapshotId,patternId:record.id,reason:reason.value.trim()})})
            const result=await response.json()
            if(!response.ok)throw Error(result.message||'ドラフトを保存できません。')
            candidatesStale=true
            message(`未承認ドラフト ${record.id} を保存しました。比較画面を更新してください。`)
            window.dispatchEvent(new Event('sael:draft-saved'))
          }catch(error){message(error.message||'ドラフトを保存できません。');update()}
        }
        row.append(title,body,detail,reason,label,save);candidates.append(row);continue
      }
      const anchor=record.extensions?.newAnchors?.[0]
      const span=anchor?.snapshot?.span
      const location=document.createElement('small')
      location.textContent=span?`${record.to.id} · L${span.startLine}–${span.endLine} · ${record.anchors[0].role}`:record.to.id
      const inspect=document.createElement('button');inspect.textContent='根拠を確認してレビュー'
      inspect.disabled=!candidatesComplete||candidatesStale
      inspect.onclick=async()=>{dialog.close();await reviewCandidate(record)}
      row.append(title,body,location,inspect);candidates.append(row)
    }
    candidatePages()
  }
  el('close').onclick=()=>dialog.close()
  cancel.onclick=async()=>{
    if(!activeJobId||!resumableKinds.has(taskKind))return
    cancel.disabled=true
    try{
      const response=await fetch(`/api/v1/tasks/${resumablePath(taskKind)}/jobs/${encodeURIComponent(activeJobId)}/cancel`,{
        method:'POST',headers:header(),body:JSON.stringify({snapshotId:plan.snapshotId})})
      const result=await response.json();if(!response.ok)throw Error(result.message||'キャンセルを要求できません。')
      message(taskKind==='propose_pattern'?'開始済みの割当を回収後、再開可能なcheckpointで停止します。未開始の割当は再開時に実行します。'
        :'開始済みの割当を回収後、再開可能なcheckpointで停止します。')
    }catch(error){message(error.message||'キャンセルを要求できません。');cancel.disabled=false}
  }
  el('kind').onchange=()=>{
    taskKind=el('kind').value
    if(!catalogs)return
    const key=taskKind==='extract_requirement'?'spec':taskKind==='propose_checkpoint_links'?'verify':taskKind==='review_change_impact'?'source':'rtl'
    const choices=catalogs[key]
    const multiple=taskKind==='review_change_impact'||taskKind==='propose_rtl_links'
    artifactPicker.set(choices.rows,{multiple,initial:taskKind!=='review_change_impact',lookup:choices.byId})
    el('artifact-label').hidden=taskKind==='propose_pattern'||taskKind==='review_conflict'||taskKind==='review_change_impact'
    if(taskKind==='review_change_impact'){
      el('artifact-label').hidden=false
      el('artifact-label').firstChild.textContent='対象ファイル（未選択なら全変更、複数選択で分割） '
    }else el('artifact-label').firstChild.textContent='対象ファイル '
    if(taskKind==='propose_rtl_links')el('artifact-label').firstChild.textContent='RTLファイル（複数選択で横断調査） '
    el('pattern-label').hidden=taskKind!=='propose_checkpoint_links'
    el('trace-label').hidden=taskKind!=='review_conflict'
    artifactPicker.show(!el('artifact-label').hidden)
    patternPicker.show(!el('pattern-label').hidden)
    tracePicker.show(!el('trace-label').hidden)
    el('plan').textContent=taskKind==='propose_pattern'?'要求・義務からパタン案を計画':taskKind==='propose_checkpoint_links'?'checkpointと検証コードの範囲をプレビュー':taskKind==='review_change_impact'?'直近snapshotの変更範囲をプレビュー':taskKind==='extract_requirement'?'仕様範囲と割当をプレビュー':taskKind==='review_conflict'?'根拠非開示で独立レビューを計画':'範囲と割当をプレビュー'
  }
  button.onclick=async()=>{
    if(activeJobId){
      dialog.showModal()
      if(activeJobState==='running'||activeJobState==='queued')
        message('バックグラウンド処理を継続しています。ダイアログは閉じても構いません。')
      if(proposalRows.length)renderCandidates()
      return
    }
    reset();message('snapshotと選択要求を固定します。プレビューはproviderへ送信しません。')
    dialog.showModal()
    if(!catalogs){
      el('plan').disabled=true;el('kind').disabled=true
      message('対象ファイルと検証項目の一覧を準備しています…')
      try{
        await initializeCatalogs()
        el('plan').disabled=false;el('kind').disabled=false
        message('snapshotと選択要求を固定します。プレビューはproviderへ送信しません。')
      }catch(error){
        message('一覧の準備に失敗しました。画面を開き直してください。')
        el('kind').disabled=false
      }
    }
  }
  window.addEventListener('sael:draft-saved',()=>{
    generation++;resultRequest++ // Ignore responses bound to the previous snapshot.
    candidatesStale=true
    run.disabled=true
    el('plan').disabled=true
    for(const inspect of candidates.querySelectorAll('button'))inspect.disabled=true
    if(activeJobId)message('候補を保存しました。残りの候補は旧snapshotの結果です。最新版へ再読込してください。')
  })
  el('plan').onclick=async()=>{
    const requirement=getCurrent()
    taskKind=el('kind').value
    if(taskKind!=='extract_requirement'&&taskKind!=='review_conflict'&&taskKind!=='propose_checkpoint_links'&&taskKind!=='review_change_impact'&&(!requirement?.id||requirement.kind!=='Requirement')){message('要求を選択してください。');return}
    if(taskKind==='propose_checkpoint_links'&&(!patternPicker.value()||!artifactPicker.value())){message('VerificationPatternと検証ファイルを選択してください。');return}
    if(taskKind==='review_conflict'&&!tracePicker.value()){message('レビュー対象のRTLリンクを選択してください。');return}
    reset();const ticket=generation;el('plan').disabled=true;el('kind').disabled=true;artifactPicker.disable(true)
    message(taskKind==='propose_pattern'?'要求・検証義務の文脈を準備しています…':taskKind==='propose_checkpoint_links'?'checkpointとbounded検証ソースを準備しています…':taskKind==='review_change_impact'?'直近snapshot差分と関連traceを準備しています…':taskKind==='extract_requirement'?'仕様をbounded sliceに分割しています…':taskKind==='review_conflict'?'自己評価を除いた仕様とRTL根拠を準備しています…':'AST/module範囲を準備しています…')
    try{
      const path=taskKind==='propose_pattern'?'patterns':taskKind==='propose_checkpoint_links'?'checkpoints':taskKind==='review_change_impact'?'impacts':taskKind==='extract_requirement'?'requirements':taskKind==='review_conflict'?'reviews':'rtl'
      const request=taskKind==='propose_pattern'?
        {snapshotId:snapshot.snapshotId,requirementIds:[requirement.id],externalAllowed:external.checked,batchStart:patternBatchStart}:
        taskKind==='extract_requirement'?{snapshotId:snapshot.snapshotId,artifactId:artifactPicker.value(),externalAllowed:external.checked}:
        taskKind==='propose_checkpoint_links'?{snapshotId:snapshot.snapshotId,patternId:patternPicker.value(),artifactId:artifactPicker.value(),externalAllowed:external.checked}:
        taskKind==='review_change_impact'?{snapshotId:snapshot.snapshotId,externalAllowed:external.checked,
          ...(artifactPicker.values().length?{artifactIds:artifactPicker.values()}:{})}:
        taskKind==='review_conflict'?{snapshotId:snapshot.snapshotId,traceId:tracePicker.value(),externalAllowed:external.checked}:
        {snapshotId:snapshot.snapshotId,summaryOnly:true,
          ...(artifactPicker.values().length>1?{artifactIds:artifactPicker.values()}:{artifactId:artifactPicker.value()}),
          requirementIds:[requirement.id],externalAllowed:external.checked}
      const asyncPlan=['propose_rtl_links','extract_requirement','propose_pattern'].includes(taskKind)
      const response=await fetch(asyncPlan?`/api/v1/tasks/${planningKind()}/plan-jobs`:`/api/v1/tasks/${path}/plan`,{method:'POST',headers:header(),
        body:JSON.stringify(request)})
      let result=await response.json()
      if(ticket!==generation)return
      patternBatchStart=0
      if(!response.ok)throw Error(result.message||'計画を作成できません。')
      if(asyncPlan){
        planningJob=result.data.jobId
        el('plan-cancel').hidden=false;el('plan-cancel').disabled=false
        el('kind').disabled=true;artifactPicker.disable(true)
        while(true){
          const poll=await fetch(`/api/v1/tasks/${planningKind()}/plan-jobs/${encodeURIComponent(planningJob)}?snapshot=${encodeURIComponent(snapshot.snapshotId)}`,
            {headers:{'X-SAEL-Session':snapshot.session||''}})
          const status=await poll.json()
          if(ticket!==generation)return
          if(!poll.ok)throw Error(status.message||'計画状態を取得できません。')
          if(status.data.state==='completed'){result={data:status.data.result};break}
          if(status.data.state==='canceled'){message('計画をキャンセルしました。');return}
          if(status.data.state==='failed')throw Error(status.data.message||'計画を作成できません。')
          await new Promise(resolve=>setTimeout(resolve,350))
        }
      }
      plan={...result.data,taskKind};renderPlan(plan)
    }catch(error){if(ticket===generation)message(error.message||'計画を作成できません。')}
    finally{if(ticket===generation){planningJob=null;el('plan-cancel').hidden=true;el('kind').disabled=false;artifactPicker.disable(false);el('plan').disabled=false}}
  }
  run.onclick=async()=>{
    if(!plan)return
    run.disabled=true;el('plan').disabled=true;const ticket=++generation
    const taskPath=taskKind==='propose_pattern'?'patterns':taskKind==='propose_checkpoint_links'?'checkpoints':taskKind==='review_change_impact'?'impacts':taskKind==='extract_requirement'?'requirements':taskKind==='review_conflict'?'reviews':'rtl'
    message('割当を実行しています。ダイアログを閉じてもバックグラウンド処理は続きます。')
    try{
      const resuming=(activeJobState==='canceled'||taskKind==='propose_rtl_links'&&rtlRetryable||taskKind==='propose_pattern'&&patternRetryable)&&activeJobId&&resumableKinds.has(taskKind)
      const endpoint=resuming?`/api/v1/tasks/${resumablePath(taskKind)}/jobs/${encodeURIComponent(activeJobId)}/resume`:
        `/api/v1/tasks/${taskPath}/execute`
      const response=await fetch(endpoint,{method:'POST',headers:header(),
        body:JSON.stringify(resuming?{snapshotId:plan.snapshotId}:
          {taskId:plan.taskId,snapshotId:plan.snapshotId})})
      const result=await response.json()
      if(ticket!==generation)return
      if(!response.ok)throw Error(result.message||'実行を開始できません。')
      const jobId=result.data.jobId||activeJobId
      activeJobId=jobId;activeJobState=result.data.state
      if(resuming){resultPage=null;resultRequest++;resultCursors.clear();candidatesComplete=false}
      if(resumableKinds.has(taskKind))try{localStorage.setItem(recoveryKeyFor(taskKind),JSON.stringify({jobId,snapshotId:plan.snapshotId}))}catch{}
      let progressSignature=''
      while(ticket===generation){
        if(taskKind==='propose_rtl_links'){
          const progressResponse=await fetch(`/api/v1/tasks/rtl/jobs/${encodeURIComponent(jobId)}?snapshot=${encodeURIComponent(plan.snapshotId)}&progress=1`,
            {headers:{'X-SAEL-Session':snapshot.session||''}})
          const progress=await progressResponse.json()
          if(ticket!==generation)return
          if(!progressResponse.ok)throw Error(progress.message||'実行状態を取得できません。')
          const signature=JSON.stringify(progress.data)
          if(signature===progressSignature){await new Promise(resolve=>setTimeout(resolve,600));continue}
          progressSignature=signature
        }
        const poll=await fetch(`/api/v1/tasks/${taskPath}/jobs/`+encodeURIComponent(jobId)+'?snapshot='+encodeURIComponent(plan.snapshotId)+(['propose_rtl_links','extract_requirement'].includes(taskKind)?'&compact=1':''),
          {headers:{'X-SAEL-Session':snapshot.session||''}})
        const status=await poll.json()
        if(ticket!==generation)return
        if(!poll.ok)throw Error(status.message||'実行状態を取得できません。')
        const job=status.data
        activeJobState=job.state
        rtlRetryable=taskKind==='propose_rtl_links'&&canRetryRtl(job)
        patternRetryable=taskKind==='propose_pattern'&&canRetryPattern(job)
        if(['propose_rtl_links','extract_requirement'].includes(taskKind))rtlUnprocessedCount=['completed','canceled','stale'].includes(job.state)?(job.data?.unprocessedRangeCount||0):0
        cancel.hidden=!resumableKinds.has(taskKind)||!['queued','running'].includes(job.state)
        message(taskKind==='propose_pattern'?`${job.message} · ${patternProgressText(job)}`:`${job.message} · ${job.completedUnits}/${job.totalUnits} batches`)
        if(job.state==='failed')throw Error(job.message)
        const jobResults=taskKind==='review_conflict'?job.data?.reviews:taskKind==='review_change_impact'?job.data?.reports:job.data?.proposals
        if(Array.isArray(jobResults)){
          const signature=jobResults.map(item=>taskKind==='extract_requirement'?item.record.id:taskKind==='review_conflict'||taskKind==='review_change_impact'?item.inputDigest:item.id).join('\0')
          if(['propose_checkpoint_links','extract_requirement'].includes(taskKind))plan.unresolved=job.data?.unresolved||[]
          const complete=job.state==='completed'
          if(signature!==candidateSignature||complete!==candidatesComplete){
            proposalRows=jobResults;proposalOffset=Math.min(proposalOffset,Math.max(0,proposalRows.length-1))
            candidateSignature=signature;candidatesComplete=complete;renderCandidates()
          }
        }
        if(job.state==='completed'){
          if(taskKind==='propose_rtl_links'&&job.data?.resultStoreVersion)await loadResultPage('proposals',0)
          if(ticket!==generation)return
          if(taskKind==='propose_pattern')patternCoverage=job.data?.obligationCoverage||null
          proposalRows=(taskKind==='review_conflict'?job.data?.reviews:taskKind==='review_change_impact'?job.data?.reports:job.data?.proposals)||[];proposalOffset=0;candidatesComplete=true
          if(['propose_checkpoint_links','extract_requirement'].includes(taskKind))plan.unresolved=job.data?.unresolved||[]
          candidateSignature=proposalRows.map(item=>taskKind==='extract_requirement'?item.record.id:taskKind==='review_conflict'||taskKind==='review_change_impact'?item.inputDigest:item.id).join('\0')
          message(`処理完了: 候補 ${resultPage?.total??proposalRows.length} 件 · 状態 ${job.data?.status||'unknown'}`+(taskKind==='propose_pattern'?` · ${patternProgressText(job)}`:''))
          renderCandidates();run.hidden=!(rtlRetryable||patternRetryable);run.textContent=rtlRetryable||patternRetryable?'失敗した割当を再試行':'実行';cancel.hidden=true;el('plan').disabled=false
          return
        }
        if(job.state==='canceled'||job.state==='stale'){
          if(job.data?.proposals){proposalRows=job.data.proposals;renderCandidates()}
          if(taskKind==='propose_rtl_links'&&job.data?.resultStoreVersion&&job.state==='canceled')
            await loadResultPage('proposals',0)
          if(ticket!==generation)return
          run.textContent=job.state==='canceled'?'残りの割当を再開':'最新版で再計画'
          message(taskKind==='propose_pattern'?`${job.message} · ${patternProgressText(job)}`:job.message);break
        }
        await new Promise(resolve=>setTimeout(resolve,600))
      }
    }catch(error){if(ticket===generation){message(error.message||'実行に失敗しました。');if(activeJobState==='stale')run.textContent='最新版で再計画'}}
    finally{if(ticket===generation){run.disabled=false;run.hidden=activeJobState==='stale'||activeJobState==='completed'&&!(rtlRetryable||patternRetryable);cancel.hidden=!resumableKinds.has(taskKind)||!['running','queued'].includes(activeJobState);el('plan').disabled=activeJobState==='running'||activeJobState==='queued'||activeJobState==='stale'}}
  }
  try{
    const saved=JSON.parse(localStorage.getItem(recoveryKey)||'null')
    if(saved&&typeof saved.jobId==='string'&&typeof saved.snapshotId==='string'){
      fetch(`/api/v1/tasks/rtl/jobs/${encodeURIComponent(saved.jobId)}?snapshot=${encodeURIComponent(saved.snapshotId)}&compact=1`,{
        headers:{'X-SAEL-Session':snapshot.session||''}}).then(async response=>{
          const result=await response.json();if(!response.ok)throw Error(result.message||'')
          const job=result.data
          if(job.state==='stale'||job.snapshotId!==snapshot.snapshotId){
            localStorage.removeItem(recoveryKey);return
          }
          if(activeJobId||plan)return                 // another restore finished first, or the user already started work
          activeJobId=job.jobId;activeJobState=job.state;taskKind='propose_rtl_links';el('kind').value='propose_rtl_links'
          rtlRetryable=canRetryRtl(job)
          rtlUnprocessedCount=job.data?.unprocessedRangeCount||0
          plan={taskId:job.taskId,snapshotId:job.snapshotId,taskKind}
          proposalRows=job.data?.proposals||[];candidatesComplete=job.state==='completed'
          candidateSignature=proposalRows.map(item=>item.id).join('\0')
          run.hidden=!['canceled','completed'].includes(job.state)
          run.textContent=rtlRetryable?'失敗した割当を再試行':job.state==='canceled'?'再起動後に残りの割当を再開':'結果を表示'
          if(job.state==='completed')run.hidden=!rtlRetryable
          message(job.state==='canceled'?'前回のcheckpointを復元しました。残りの割当を再開できます。':'前回のRTLタスクcheckpointを復元しました。')
          renderCandidates()
          if(['completed','canceled'].includes(job.state)&&job.data?.resultStoreVersion)await loadResultPage('proposals',0)
        }).catch(()=>{})
    }
  }catch{}
  try{
    // A pattern job interrupted by a restart or a closed tab is restored from its server-side checkpoint.
    const saved=JSON.parse(localStorage.getItem(recoveryKeyFor('propose_pattern'))||'null')
    if(saved&&typeof saved.jobId==='string'&&typeof saved.snapshotId==='string'){
      fetch(`/api/v1/tasks/patterns/jobs/${encodeURIComponent(saved.jobId)}?snapshot=${encodeURIComponent(saved.snapshotId)}`,{
        headers:{'X-SAEL-Session':snapshot.session||''}}).then(async response=>{
          if(!response.ok){
            if(!activeJobId&&!plan){
              localStorage.removeItem(recoveryKeyFor('propose_pattern'))
              message('前回のパタン生成は復元できません（checkpointが失効しているか破損しています）。最新版で新しいタスクを作成してください。')
            }
            return
          }
          const job=(await response.json()).data
          if(activeJobId||plan)return                 // another restore finished first, or the user already started work
          if(job.state==='stale'||job.snapshotId!==snapshot.snapshotId){
            message(job.state==='stale'?`前回のパタン生成は失効しています。${job.message}`:'前回のパタン生成は現在のスナップショットと一致しないため失効しています。最新版で新しいタスクを作成してください。')
            return
          }
          activeJobId=job.jobId;activeJobState=job.state;taskKind='propose_pattern';el('kind').value='propose_pattern'
          patternRetryable=canRetryPattern(job)
          plan={taskId:job.taskId,snapshotId:job.snapshotId,taskKind}
          proposalRows=job.data?.proposals||[];candidatesComplete=job.state==='completed'
          patternCoverage=job.data?.obligationCoverage||null
          candidateSignature=proposalRows.map(item=>item.id).join('\0')
          run.hidden=job.state!=='canceled'&&!patternRetryable
          run.textContent=patternRetryable?'失敗した割当を再試行':'再起動後に残りの割当を再開'
          message(job.state==='canceled'
            ?`前回のcheckpointを復元しました（${patternProgressText(job)}）。残りの割当だけを再開できます。`
            :job.state==='completed'?`前回のパタン生成結果を復元しました（${patternProgressText(job)}）。`:`${job.message} · ${patternProgressText(job)}`)
          renderCandidates()
        }).catch(()=>{})
    }
  }catch{}
}
