import {request as fetch,readPermissionSignal} from '../../services/connection.mjs'
import {createRangeReader} from '../../services/range-reader.mjs'
import {createDraftHistory} from './draft-history.mjs'
import {formatStatement,parseStatement} from './statement-conversion.mjs'
import {booleanCombinationPage} from './boolean-combinations.mjs'
import {timingDraft,parseTimingDraft} from './timing-draft.mjs'
import {numericDraft} from './numeric-draft.mjs'
import {conditionOverlap,exceptionDraft,parseExceptionDraft} from './exception-preview.mjs'
import {draftRecovery,previousDrafts,submissionRecovery,submissionFingerprint,checkSubmission} from './session-draft.mjs'

const continuationKey='sael:manual-requirement-continuation:v1'
export function takeManualSourceContinuation(snapshot,store,storage=window.sessionStorage){
  let value
  try{
    const raw=storage.getItem(continuationKey)
    if(!raw)return null
    storage.removeItem(continuationKey);value=JSON.parse(raw)
  }catch{return null}
  if(value.projectId!==snapshot.projectId||value.profileId!==snapshot.profileId)return null
  const file=store.get(value.artifactId)
  if(snapshot.snapshotId===value.snapshotId||file?.artifactKind!=='spec'||file.hash!==value.hash||
      !Number.isSafeInteger(value.line)||value.line<1)
    return {error:'保存前の版または原文が変わりました。仕様の位置を確認してください。'}
  return {artifactId:file.id,line:value.line}
}

export function setupFirstRequirement(snapshot,store){
  const panel=document.createElement('form')
  panel.innerHTML='<h3>最初の要求を登録</h3><p>仕様成果物と原文の行・列を指定してください。</p>'+
    '<label>仕様 <select name="artifact"></select></label>'+
    '<label>範囲 <input name="range" required placeholder="1:1-1:10" pattern="[0-9]+:[0-9]+-[0-9]+:[0-9]+"></label>'+
    '<button>原文を確認して要求化</button><p role="alert"></p>'
  document.querySelector('#spec').replaceChildren(panel)
  const select=panel.elements.artifact
  for(const file of store.destinationsFor(['spec']))
    if(file.profiles?.includes(snapshot.profileId))select.add(new Option(file.path,file.id))
  panel.onsubmit=async event=>{
    event.preventDefault()
    try{await openManualRequirement(snapshot,store.get(select.value),panel.elements.range.value,store)}
    catch(error){panel.querySelector('[role=alert]').textContent=error.message}
  }
}

export async function openManualRequirement(snapshot,file,range,store,{revisionId=null}={}){
  const match=/^(\d+):(\d+)-(\d+):(\d+)$/.exec(range)
  if(!match||file?.artifactKind!=='spec')throw Error('仕様原文の範囲を選択してください。')
  const [startLine,startColumn,endLine,endColumn]=match.slice(1).map(Number)
  const span={startLine,startColumn,endLine,endColumn}
  const controller=new AbortController()
  const read=createRangeReader(controller.signal)
  const quote=await read(file,span,snapshot.page)
  const dialog=document.createElement('dialog')
  dialog.id='manual-requirement-dialog'
  dialog.innerHTML=`<form>
    <header><strong>仕様から要求を草案登録</strong><span><button type="button" data-undo>元に戻す</button>
      <button type="button" data-redo>やり直す</button><button type="button" data-close>閉じる</button></span></header>
    <small data-location></small><pre data-quote></pre>
    <details data-existing><summary>既存要求を検索・比較</summary>
      <label>ID・名称の語頭 <input type="search" data-existing-query maxlength="100"></label>
      <label>比較対象 <select data-existing-select></select></label>
      <p data-existing-status role="status"></p><section data-existing-comparison></section>
      <button type="button" data-revise-existing hidden>選択した要求から改訂草案を作成</button></details>
    <input type="hidden" name="revises"><p data-revision-status role="status"></p>
    <button type="button" data-load-revision hidden>選択した要求を改訂元として読み込む</button>
    <button type="button" data-clear-revision hidden>改訂元の指定を解除</button>
    <label>要求 ID <input name="id" required pattern="[A-Z](?:[A-Z0-9_]|-)*" placeholder="REQ-"></label>
    <p data-id-status role="status"></p>
    <button type="button" data-compare-id hidden>同じ ID の要求を比較</button>
    <label>名称 <input name="title" required></label>
    <label>要求文 <textarea name="statement" required></textarea></label>
    <label>分類 <select name="scope"><option value="leaf">leaf</option><option value="composite">composite</option><option value="informative">informative</option></select></label>
    <label>親要求 ID <input name="parent"></label>
    <label>適用条件 <input name="condition" required></label>
    <details data-signal-picker data-signal-controls><summary>RTL 信号候補</summary>
      <label>RTL ファイル検索 <input type="search" data-rtl-query></label>
      <label>RTL <select data-rtl-file></select></label>
      <label>モジュール <input data-rtl-module maxlength="256"></label>
      <label>信号名の語頭 <input data-signal-prefix maxlength="256"></label>
      <button type="button" data-find-signals>信号を検索</button>
      <p data-signal-status role="status"></p><div data-signal-results></div>
      <button type="button" data-more-signals hidden>次の信号</button>
      <section><h4>条件組合せプレビュー</h4><p>同じモジュールの単一ビット信号を最大8個選択します。0/1 の組合せを表示します。X/Z と期待結果は別途確認してください。</p>
        <p data-combination-target>追加先　適用条件</p>
        <div data-combination-signals></div><p data-combination-status role="status"></p>
        <div data-combination-table></div><button type="button" data-combination-prev hidden>前へ</button>
        <button type="button" data-combination-next hidden>次へ</button></section>
    </details>
    <fieldset data-acceptance><legend>受入条件</legend><div data-rows></div>
      <button type="button" data-add>条件を追加</button></fieldset>
    <details data-statement-conversion><summary>本文と構造化条件の変換</summary>
      <p>入力した条件と期待結果から本文候補を作成します。原文や現在の本文は確認するまで変更しません。</p>
      <button type="button" data-build-statement>変換候補を表示</button>
      <section data-conversion-preview hidden><strong>現在の本文</strong><pre data-current-statement></pre>
        <strong>構造化条件からの候補</strong><pre data-candidate-statement></pre>
        <button type="button" data-apply-statement>候補を本文に適用</button></section>
      <button type="button" data-parse-statement>本文から構造化条件の候補を確認</button>
      <section data-parse-preview hidden><strong>現在の構造化条件</strong><pre data-current-structure></pre>
        <strong>本文からの候補</strong><pre data-parsed-structure></pre>
        <button type="button" data-apply-structure>候補を構造化条件に適用</button></section>
      <p data-conversion-status role="status"></p>
    </details>
    <label>登録理由 <textarea name="reason" required maxlength="2000"></textarea></label>
    <button type="button" data-preview>内容を確認</button>
    <section data-preview-summary hidden aria-label="原文と要求の比較"></section>
    <details data-preview-json hidden><summary>登録データ詳細</summary><pre data-preview-text></pre></details>
    <label><input type="checkbox" data-confirm> 原文・要求・適用条件を確認した</label>
    <button type="submit" data-save disabled>未承認の草案を保存</button>
    <button type="button" data-check-submission hidden>保存状態を確認</button>
    <button type="button" data-reset-submission hidden>同じ要求 ID で入力を修正</button>
    <p role="alert" data-status></p>
    <section data-saved-actions hidden><button type="button" data-reload>新版を開く</button>
      <button type="button" data-next-source>原文の続きから次の要求へ</button></section>
  </form>`
  document.body.append(dialog)
  const find=s=>dialog.querySelector(s), form=find('form')
  find('[data-location]').textContent=file.path+' · '+range+' · '+file.hash.slice(0,12)
  find('[data-quote]').textContent=quote
  form.elements.statement.value=quote
  if(store){
    let ticket=0, timer=null
    const query=find('[data-existing-query]'), select=find('[data-existing-select]')
    const status=find('[data-existing-status]'), comparison=find('[data-existing-comparison]')
    async function search(){
      clearTimeout(timer);timer=null
      const current=++ticket
      const term=query.value
      delete status.dataset.query
      select.replaceChildren();comparison.replaceChildren();find('[data-revise-existing]').hidden=true;status.textContent='検索中…'
      const results=await store.searchDestinations(['Requirement'],query.value,
        r=>r.lifecycle!=='deprecated'&&r.applicability?.profiles?.includes(snapshot.profileId),
        ()=>current===ticket&&!controller.signal.aborted,100)
      if(current!==ticket||controller.signal.aborted)return
      select.add(new Option('比較対象を選択',''))
      for(const r of results)select.add(new Option(r.id+' · '+r.title,r.id))
      status.dataset.query=term
      status.textContent=results.length+' 件'+(results.length===100?' · 語頭を絞ってください。':'')
    }
    function compare(){
      comparison.replaceChildren()
      const r=store.get(select.value)
      find('[data-revise-existing]').hidden=r?.kind!=='Requirement'
      if(r?.kind!=='Requirement')return
      for(const [label,value] of [['既存要求',r.id+' · '+r.title],['本文',r.statement],
        ['適用条件',r.applicability?.condition],['受入条件',(r.acceptance||[]).map(a=>[a.id,a.condition,a.expected].filter(Boolean).join(' · ')).join('\n')]]){
        const heading=document.createElement('strong'), content=document.createElement('pre')
        heading.textContent=label;content.textContent=value||'未記録';comparison.append(heading,content)
      }
    }
    query.oninput=()=>{
      ++ticket;clearTimeout(timer);select.replaceChildren();comparison.replaceChildren()
      find('[data-revise-existing]').hidden=true;delete status.dataset.query
      status.textContent='検索待機中…';timer=setTimeout(search,200)
    }
    select.onchange=compare
    const applyRevision=r=>{
      if(r?.kind!=='Requirement'||r.lifecycle==='deprecated'||!r.applicability?.profiles?.includes(snapshot.profileId))return
      checkpoint();restoring=true
      const f=form.elements
      f.revises.value=r.id;f.id.value='';f.title.value=r.title;f.statement.value=r.statement
      f.scope.value=r.verificationScope;f.parent.value=r.parent||'';f.condition.value=r.applicability.condition
      find('[data-rows]').replaceChildren()
      for(const item of r.acceptance||[]){
        const row=addRow()
        for(const key of ['id','condition','expected','timing','observables','exceptions'])
          row.querySelector('[data-'+key+']').value=Array.isArray(item[key])?item[key].join(', '):item[key]||''
      }
      restoring=false;syncScope();updateRevision();invalidate();checkpoint()
      find('[data-existing]').open=false;f.id.focus()
    }
    find('[data-revise-existing]').onclick=()=>applyRevision(store.get(select.value))
    if(revisionId){
      const load=find('[data-load-revision]'),record=store.get(revisionId)
      if(record?.kind==='Requirement'&&record.applicability?.profiles?.includes(snapshot.profileId)){
        load.hidden=false;load.textContent='改訂元を読み込む · '+record.id
        load.onclick=()=>{if(!changed()||
          window.confirm('現在の入力を改訂元の内容で置き換えますか？'))applyRevision(record)}
      }
    }
    const id=form.elements.id, idStatus=find('[data-id-status]'), compareId=find('[data-compare-id]')
    function checkId(){
      const existing=store.get(id.value.trim()), duplicate=existing?.kind==='Requirement'
      idStatus.textContent=duplicate?'この要求 ID は現在の版に存在します。新規登録には別の ID が必要です。':''
      compareId.hidden=!duplicate
    }
    id.addEventListener('input',checkId)
    compareId.onclick=()=>{
      const existing=store.get(id.value.trim())
      if(existing?.kind!=='Requirement')return
      query.value=existing.id
      search().then(()=>{
        find('[data-existing]').open=true
        if(Array.from(select.options).some(option=>option.value===existing.id)){
          select.value=existing.id;compare()
        }
      })
    }
    find('[data-existing]').ontoggle=event=>{if(event.target.open&&!select.options.length&&!timer)search()}
    controller.signal.addEventListener('abort',()=>{++ticket;clearTimeout(timer)},{once:true})
  }else find('[data-existing]').hidden=true
  if(store){
    const picker=find('[data-signal-picker]'), files=find('[data-rtl-file]'), status=find('[data-signal-status]')
    let fileTicket=0, signalRequest=null, cursor=null, queryKey='', target=form.elements.condition, debounce=null
    let combination=[], combinationScope='', combinationStart=0, conditionTarget=form.elements.condition
    const combinationStatus=find('[data-combination-status]')
    function paintCombination(){
      const chips=find('[data-combination-signals]'), table=find('[data-combination-table]')
      chips.replaceChildren();table.replaceChildren()
      find('[data-combination-prev]').hidden=combinationStart===0
      find('[data-combination-next]').hidden=true
      for(const name of combination){
        const remove=document.createElement('button');remove.type='button';remove.textContent=name+' ×'
        remove.onclick=()=>{combination=combination.filter(n=>n!==name);combinationStart=0
          if(!combination.length)combinationScope='';paintCombination()}
        chips.append(remove)
      }
      if(!combination.length){combinationStatus.textContent='信号を選択してください。';return}
      const page=booleanCombinationPage(combination,combinationStart)
      combinationStatus.textContent=combinationScope+' · '+page.total+' 組合せ · '+(combinationStart+1)+'–'+(combinationStart+page.rows.length)
      const grid=document.createElement('table'), head=grid.createTHead().insertRow()
      for(const label of [...combination,'操作']){const cell=document.createElement('th');cell.textContent=label;head.append(cell)}
      const body=grid.createTBody()
      for(const row of page.rows){
        const tr=body.insertRow()
        for(const value of row.values)tr.insertCell().textContent=String(value)
        const action=document.createElement('button');action.type='button';action.textContent='条件へ追加'
        action.onclick=()=>{
          const condition=conditionTarget?.isConnected?conditionTarget:form.elements.condition
          const previous=condition.value.trim()
          condition.value=previous?'('+previous+") && ("+row.expression+')':row.expression
          condition.dispatchEvent(new Event('input',{bubbles:true}));condition.dispatchEvent(new Event('change',{bubbles:true}));condition.focus()
        }
        tr.insertCell().append(action)
      }
      table.append(grid);find('[data-combination-next]').hidden=page.next===null
    }
    find('[data-combination-prev]').onclick=()=>{combinationStart=Math.max(0,combinationStart-32);paintCombination()}
    find('[data-combination-next]').onclick=()=>{combinationStart+=32;paintCombination()}
    paintCombination()
    async function findFiles(){
      const ticket=++fileTicket
      const rows=await store.searchDestinations(['rtl'],find('[data-rtl-query]').value,
        r=>r.profiles?.includes(snapshot.profileId),()=>ticket===fileTicket&&!controller.signal.aborted,100)
      if(ticket!==fileTicket||controller.signal.aborted)return
      files.replaceChildren(new Option('RTL を選択',''))
      for(const row of rows)files.add(new Option(row.path||row.id,row.id))
      status.textContent=rows.length+' ファイル候補'+(rows.length===100?' · 検索で絞ってください。':'')
    }
    picker.ontoggle=()=>{if(picker.open&&!files.options.length)findFiles()}
    find('[data-rtl-query]').oninput=()=>{++fileTicket;clearTimeout(debounce);debounce=setTimeout(findFiles,200)}
    function resetSignals(){
      signalRequest?.abort();cursor=null;queryKey='';find('[data-more-signals]').hidden=true
      find('[data-signal-results]').replaceChildren()
    }
    for(const input of [files,find('[data-rtl-module]'),find('[data-signal-prefix]')])input.oninput=resetSignals
    form.addEventListener('focusin',event=>{
      if(event.target.matches('[name="condition"],[data-condition],[data-expected],[data-observables]'))target=event.target
      if(event.target.matches('[name="condition"],[data-condition]')){
        conditionTarget=event.target
        const row=conditionTarget.closest('[data-row]')
        find('[data-combination-target]').textContent='追加先　'+(row?row.querySelector('[data-id]').value:'適用条件')
      }
    })
    async function signals(next=false){
      const params=new URLSearchParams({snapshot:snapshot.snapshotId,artifact:files.value,
        module:find('[data-rtl-module]').value.trim(),prefix:find('[data-signal-prefix]').value.trim()})
      const key=params.toString()
      if(!files.value||!/^[A-Za-z_][A-Za-z0-9_$]{0,255}$/.test(params.get('module'))||
        !/^[A-Za-z0-9_$]{0,256}$/.test(params.get('prefix'))){status.textContent='RTL とモジュール名を指定してください。';return}
      if(next&&(cursor===null||key!==queryKey))return
      signalRequest?.abort();const owner=signalRequest=new AbortController()
      if(next)params.set('start',String(cursor));else find('[data-signal-results]').replaceChildren()
      status.textContent='信号を取得中…';find('[data-more-signals]').hidden=true
      try{
        const response=await fetch('/api/v1/rtl-signals?'+params,{signal:owner.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
        if(!response.ok)throw Error('信号を取得できません。版とモジュールを確認してください。')
        const {data}=await response.json()
        if(owner.signal.aborted)return
        cursor=data.nextStart;queryKey=key
        status.textContent=data.status==='available'?'構文上の宣言候補 · 型幅未確定は ?':(data.reason||'解析できません。')
        for(const row of data.items){
          const button=document.createElement('button');button.type='button'
          button.textContent=row.name+' · '+(row.direction||'内部')+' · '+(row.width??'?')+' bit'
          button.onclick=()=>{
            if(!target.isConnected)return
            const separator=target.matches('[data-observables]')?(target.value.trim()?', ':''):(target.value?' ':'')
            target.value+=separator+row.name;target.dispatchEvent(new Event('input',{bubbles:true}))
            target.dispatchEvent(new Event('change',{bubbles:true}));target.focus()
          }
          find('[data-signal-results]').append(button)
          const add=document.createElement('button');add.type='button';add.textContent='組合せに追加 · '+row.name
          add.disabled=row.width!==1
          add.onclick=()=>{
            const scope=files.value+' / '+find('[data-rtl-module]').value.trim()
            if(combinationScope&&combinationScope!==scope){combinationStatus.textContent='先に既存の信号を除去してください。';return}
            if(combination.includes(row.name)||combination.length>=8){combinationStatus.textContent='重複または8信号の上限です。';return}
            combinationScope=scope;combination.push(row.name);combinationStart=0;paintCombination()
          }
          find('[data-signal-results]').append(add)
        }
        find('[data-more-signals]').hidden=cursor===null
      }catch(error){if(!owner.signal.aborted)status.textContent=error.message}
    }
    find('[data-find-signals]').onclick=()=>signals()
    find('[data-more-signals]').onclick=()=>signals(true)
    controller.signal.addEventListener('abort',()=>{signalRequest?.abort();clearTimeout(debounce)},{once:true})
  }else find('[data-signal-picker]').hidden=true
  function updateRevision(){
    const ref=form.elements.revises.value
    find('[data-revision-status]').textContent=ref?'改訂元　'+ref+' · 元の要求は保持されます。新しい要求 ID を指定してください。':''
    find('[data-clear-revision]').hidden=!ref
  }
  find('[data-clear-revision]').onclick=()=>{checkpoint();form.elements.revises.value='';updateRevision();invalidate();checkpoint()}
  let serial=0, ready=false
  function invalidate(){
    ready=false
    find('[data-confirm]').checked=false
    find('[data-save]').disabled=true
    find('[data-preview-summary]').hidden=true;find('[data-preview-json]').hidden=true
    find('[data-conversion-preview]').hidden=true
    find('[data-parse-preview]').hidden=true
  }
  function addRow(){
    const row=document.createElement('div')
    row.dataset.row=''
    row.innerHTML='<label>条件 ID <input data-id required></label>'+
      '<label>成立条件 <input data-condition required></label>'+
      '<label>期待結果 <input data-expected required></label>'+
      '<label>時点 <input data-timing required></label>'+
      '<label>観測信号（カンマ区切り） <input data-observables required></label>'+
      '<label>例外（カンマ区切り） <input data-exceptions></label>'+
      `<details data-timing-helper><summary>時刻条件を組み立てる</summary>
        <label>起点イベント <input data-time-origin></label><label>クロック・ドメイン <input data-time-clock></label>
        <label>遅延 <input data-time-delay inputmode="decimal"></label>
        <label>単位 <select data-time-unit><option value="cycle">cycle</option><option value="ns">ns</option><option value="ps">ps</option></select></label>
        <label>観測位相 <select data-time-phase><option value="未確定">未確定</option><option value="pre">pre</option><option value="sample">sample</option><option value="post">post</option></select></label>
        <button type="button" data-time-preview>時刻候補を確認</button><p data-time-status role="status"></p>
        <section data-time-comparison hidden><strong>現在の時刻</strong><pre data-time-before></pre>
          <strong>起点 → 遅延 → 観測</strong><pre data-time-after></pre>
          <button type="button" data-time-apply>時刻欄に適用</button></section></details>
      <details data-numeric-helper><summary>整数の期待値と境界を確認</summary>
        <label>信号 <input data-num-signal></label><label>幅 (bit) <input data-num-width inputmode="numeric"></label>
        <label>符号 <select data-num-signed><option value="unsigned">unsigned</option><option value="signed">signed</option></select></label>
        <label>単位 <input data-num-unit></label><label>期待値 <input data-num-value inputmode="numeric"></label>
        <label>上位制約の最小値 <input data-num-min inputmode="numeric"></label>
        <label>上位制約の最大値 <input data-num-max inputmode="numeric"></label>
        <label>上位制約の単位 <input data-num-limit-unit></label>
        <button type="button" data-num-preview>境界と候補を確認</button><p data-num-status role="status"></p>
        <section data-num-comparison hidden><strong>現在の期待結果</strong><pre data-num-before></pre>
          <strong>期待結果候補</strong><pre data-num-after></pre><button type="button" data-num-apply>期待結果欄に適用</button></section>
      </details>
      <details data-exception-helper><summary>例外と優先順位を比較</summary>
        <label>例外条件 <input data-ex-condition></label><label>例外時の動作 <input data-ex-effect></label>
        <label>優先順位（未入力は未確定） <input data-ex-priority inputmode="numeric"></label>
        <button type="button" data-ex-preview>基本条件・既存例外と比較</button><p data-ex-status role="status"></p>
        <section data-ex-comparison hidden><strong>例外候補</strong><pre data-ex-candidate></pre>
          <button type="button" data-ex-apply>例外欄に追加</button></section></details>`+
      '<button type="button" data-remove>削除</button>'
    const time=k=>row.querySelector('[data-time-'+k+']'), timing=row.querySelector('[data-timing]')
    const comparison=time('comparison'), status=time('status')
    let candidate=null, loadedTiming=null
    row.querySelector('[data-timing-helper]').ontoggle=event=>{
      if(!event.target.open)return
      if(loadedTiming===timing.value)return
      loadedTiming=timing.value;candidate=null;comparison.hidden=true
      const parsed=parseTimingDraft(timing.value)
      for(const key of ['origin','clock','delay','unit','phase'])time(key).value=parsed?.[key]??({unit:'cycle',phase:'未確定'}[key]||'')
    }
    timing.addEventListener('input',()=>{candidate=null;comparison.hidden=true})
    row.querySelector('[data-timing-helper]').addEventListener('input',()=>{candidate=null;comparison.hidden=true})
    time('preview').onclick=()=>{
      try{
        candidate=timingDraft(Object.fromEntries(['origin','clock','delay','unit','phase'].map(k=>[k,time(k).value])))
        time('before').textContent=timing.value||'未記録';time('after').textContent=candidate
        comparison.hidden=false;status.textContent=''
      }catch(error){candidate=null;comparison.hidden=true;status.textContent=error.message}
    }
    time('apply').onclick=()=>{
      if(!candidate||comparison.hidden)return
      checkpoint();timing.value=candidate;invalidate();checkpoint()
      row.querySelector('[data-timing-helper]').open=false
    }
    const num=k=>row.querySelector('[data-num-'+k+']'), numericComparison=num('comparison')
    let numericCandidate=null
    row.querySelector('[data-numeric-helper]').addEventListener('input',()=>{numericCandidate=null;numericComparison.hidden=true})
    row.querySelector('[data-expected]').addEventListener('input',()=>{numericCandidate=null;numericComparison.hidden=true})
    num('preview').onclick=()=>{
      try{
        const fields=Object.fromEntries(['signal','width','signed','unit','value','min','max'].map(k=>[k,num(k).value.trim()]))
        fields.limitUnit=num('limit-unit').value.trim()
        const result=numericDraft(fields)
        num('status').textContent='表現範囲 '+result.lower+'..'+result.upper+(result.issues.length?' · '+result.issues.join(' · '):'')
        numericCandidate=result.candidate;numericComparison.hidden=!numericCandidate
        num('before').textContent=row.querySelector('[data-expected]').value||'未記録';num('after').textContent=numericCandidate||''
      }catch(error){numericCandidate=null;numericComparison.hidden=true;num('status').textContent=error.message}
    }
    num('apply').onclick=()=>{
      if(!numericCandidate||numericComparison.hidden)return
      checkpoint();row.querySelector('[data-expected]').value=numericCandidate;invalidate();checkpoint()
      row.querySelector('[data-numeric-helper]').open=false
    }
    const ex=k=>row.querySelector('[data-ex-'+k+']'), exceptions=row.querySelector('[data-exceptions]')
    let exceptionCandidate=null
    const hideException=()=>{exceptionCandidate=null;ex('comparison').hidden=true}
    row.querySelector('[data-exception-helper]').addEventListener('input',hideException)
    row.querySelector('[data-condition]').addEventListener('input',hideException)
    exceptions.addEventListener('input',hideException)
    ex('preview').onclick=()=>{
      hideException()
      try{
        const condition=ex('condition').value.trim(), priority=ex('priority').value.trim()
        const value=exceptionDraft(condition,ex('effect').value,priority)
        const overlap=conditionOverlap(row.querySelector('[data-condition]').value,condition)
        const messages=[overlap.status==='overlap'?'基本条件と重なる候補 '+JSON.stringify(overlap.witness):
          overlap.status==='disjoint'?'0/1 条件では基本条件と重なりません。':'基本条件との重なりは未判定です。']
        for(const text of exceptions.value.split(',').map(v=>v.trim()).filter(Boolean)){
          const prior=parseExceptionDraft(text)
          if(!prior){messages.push('既存の自由記述例外は未判定です。');continue}
          const result=conditionOverlap(prior.condition,condition)
          messages.push(text+' · '+(result.status==='overlap'?'重なり候補 '+JSON.stringify(result.witness):
            result.status==='disjoint'?'0/1 条件で重なりなし':'重なり未判定')+
            (result.status==='overlap'&&(!priority||!prior.priority||Number(priority)===Number(prior.priority))?' · 優先順位の確認が必要':''))
        }
        exceptionCandidate=value;ex('candidate').textContent=value;ex('status').textContent=messages.join('\n')
        ex('comparison').hidden=false
      }catch(error){ex('status').textContent=error.message}
    }
    ex('apply').onclick=()=>{
      if(!exceptionCandidate||ex('comparison').hidden)return
      checkpoint();exceptions.value=[exceptions.value.trim(),exceptionCandidate].filter(Boolean).join(', ')
      invalidate();checkpoint();hideException();row.querySelector('[data-exception-helper]').open=false
    }
    row.querySelector('[data-id]').value='AC-'+(++serial)
    row.querySelector('[data-remove]').onclick=()=>{row.remove();invalidate();checkpoint()}
    find('[data-rows]').append(row)
    invalidate()
    checkpoint()
    return row
  }
  let history=null, initial=null, saving=false, saved=false, restoring=false
  const storage={
    get length(){return window.sessionStorage.length},key:i=>window.sessionStorage.key(i),
    getItem:key=>window.sessionStorage.getItem(key),
    setItem:(key,value)=>window.sessionStorage.setItem(key,value),
    removeItem:key=>window.sessionStorage.removeItem(key)
  }
  const identity={projectId:snapshot.projectId,snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,
    artifactId:file.id,contentHash:file.hash,range}
  const recovery=draftRecovery(storage,identity), submission=submissionRecovery(storage,identity)
  let pendingSubmission=submission.read(), reviseSubmission=false
  const checkButton=find('[data-check-submission]')
  const resetButton=find('[data-reset-submission]')
  checkButton.hidden=!pendingSubmission
  const recoveryStatus=document.createElement('small')
  recoveryStatus.dataset.recoveryStatus=''
  recoveryStatus.setAttribute('role','status')
  form.prepend(recoveryStatus)
  let timer=null, awaitingRecovery=false, composing=false
  function flush(){
    clearTimeout(timer);timer=null
    if(readPermissionSignal().aborted||awaitingRecovery||saved||restoring||composing||!initial)return false
    const value=capture()
    if(JSON.stringify(value)===JSON.stringify(initial)){recovery.clear();recoveryStatus.textContent='';return true}
    const ok=recovery.write(value)
    recoveryStatus.textContent=ok?'このタブに復元用草案を保存しました。':'タブ内の草案保存に失敗しました。'
    return ok
  }
  function scheduleRecovery(){
    if(readPermissionSignal().aborted||!history||restoring||awaitingRecovery||saved||composing)return
    clearTimeout(timer);timer=setTimeout(flush,300)
  }
  function capture(){
    const f=form.elements
    return {fields:Object.fromEntries(['id','title','statement','scope','parent','condition','reason','revises']
      .map(k=>[k,f[k].value])),rows:Array.from(dialog.querySelectorAll('[data-row]'),row=>
      Object.fromEntries(['id','condition','expected','timing','observables','exceptions']
        .map(k=>[k,row.querySelector('[data-'+k+']').value])))}
  }
  function updateHistory(){
    find('[data-undo]').disabled=!history?.canUndo||saving
    find('[data-redo]').disabled=!history?.canRedo||saving
  }
  function checkpoint(){
    if(history&&!restoring&&!composing){history.record(capture());updateHistory();scheduleRecovery()}
  }
  function restore(value){
    restoring=true
    for(const [key,v] of Object.entries(value.fields))form.elements[key].value=v
    find('[data-rows]').replaceChildren()
    for(const data of value.rows){
      const row=addRow()
      for(const [key,v] of Object.entries(data))row.querySelector('[data-'+key+']').value=v
    }
    syncScope()
    updateRevision()
    restoring=false
    invalidate()
    updateHistory()
  }
  addRow()
  initial=capture()
  history=createDraftHistory(initial)
  updateHistory()
  const recovered=recovery.read()
  const older=recovered?[]:previousDrafts(storage,identity)
  let recoveryBanner=null
  if(recovered){
    awaitingRecovery=true
    recoveryBanner=document.createElement('section')
    recoveryBanner.innerHTML='<p>このタブに同じ原文の未保存草案があります。</p>'+
      '<button type="button" data-restore>草案を復元</button> <button type="button" data-discard>草案を破棄</button>'
    dialog.insertBefore(recoveryBanner,form);form.inert=true
    function decide(restoreDraft){
      awaitingRecovery=false;form.inert=false;recoveryBanner.remove()
      if(restoreDraft){restore(recovered);checkpoint();recoveryStatus.textContent='草案を復元しました。'}
      else recovery.clear()
    }
    recoveryBanner.querySelector('[data-restore]').onclick=()=>decide(true)
    recoveryBanner.querySelector('[data-discard]').onclick=()=>decide(false)
  }else if(older.length){
    awaitingRecovery=true;form.inert=true
    recoveryBanner=document.createElement('section')
    recoveryBanner.innerHTML='<p>同じ原文を参照する旧版の草案があります。内容を確認してから現在の入力にコピーできます。</p>'+
      '<label>旧版 <select data-version></select></label><pre data-old-preview></pre>'+
      '<button type="button" data-copy>現在の入力にコピー</button> <button type="button" data-dismiss>閉じる</button>'
    const select=recoveryBanner.querySelector('[data-version]'), preview=recoveryBanner.querySelector('[data-old-preview]')
    for(const [i,draft] of older.entries())select.add(new Option(draft.snapshotId.slice(0,16),String(i)))
    const show=()=>{preview.textContent=JSON.stringify(older[Number(select.value)].value,null,2)}
    select.onchange=show;show()
    function dismiss(){awaitingRecovery=false;form.inert=false;recoveryBanner.remove()}
    recoveryBanner.querySelector('[data-copy]').onclick=()=>{
      const value=older[Number(select.value)].value;dismiss();restore(value);checkpoint()
      recoveryStatus.textContent='旧版の草案を入力にコピーしました。現在の版で再確認してください。'
    }
    recoveryBanner.querySelector('[data-dismiss]').onclick=dismiss
    dialog.insertBefore(recoveryBanner,form)
  }
  find('[data-undo]').onclick=()=>{checkpoint();restore(history.undo())}
  find('[data-redo]').onclick=()=>restore(history.redo())
  find('[data-add]').onclick=addRow
  function syncScope(){
    find('[data-acceptance]').hidden=form.elements.scope.value==='informative'
    find('[data-acceptance]').disabled=form.elements.scope.value==='informative'
  }
  form.elements.scope.onchange=()=>{
    syncScope()
    invalidate()
  }
  form.addEventListener('change',checkpoint)
  form.addEventListener('compositionstart',()=>{composing=true;clearTimeout(timer)})
  form.addEventListener('compositionend',()=>{composing=false;checkpoint();scheduleRecovery()})
  form.addEventListener('keydown',event=>{
    if(composing||event.isComposing||event.key==='Process'||event.altKey||event.metaKey||!event.ctrlKey)return
    if(event.key.toLowerCase()==='s'){
      event.preventDefault()
      if(!saving&&!awaitingRecovery){
        find('[data-preview]').click()
        if(ready)find('[data-confirm]').focus()
      }
    }
  })
  form.addEventListener('input',event=>{
    if(event.target.closest('[data-signal-controls],[data-timing-helper],[data-numeric-helper],[data-exception-helper]')||event.target.matches('[data-existing-query],[data-existing-select]'))return
    if(event.target!==find('[data-confirm]')){invalidate();scheduleRecovery()}
    else find('[data-save]').disabled=!ready||!event.target.checked
  })
  const list=s=>s.split(',').map(v=>v.trim()).filter(Boolean)
  let statementCandidate=null
  find('[data-build-statement]').onclick=()=>{
    statementCandidate=formatStatement(payload())
    find('[data-current-statement]').textContent=form.elements.statement.value
    find('[data-candidate-statement]').textContent=statementCandidate||'変換できる入力がありません。'
    find('[data-apply-statement]').disabled=!statementCandidate
    find('[data-conversion-preview]').hidden=false
  }
  find('[data-apply-statement]').onclick=()=>{
    if(!statementCandidate||find('[data-conversion-preview]').hidden)return
    checkpoint()
    form.elements.statement.value=statementCandidate
    invalidate();checkpoint()
    find('[data-status]').textContent='本文候補を適用しました。元の本文は「元に戻す」で復元できます。'
  }
  let structureCandidate=null
  find('[data-parse-statement]').onclick=()=>{
    const status=find('[data-conversion-status]')
    find('[data-parse-preview]').hidden=true;structureCandidate=null
    try{
      const candidate=parseStatement(form.elements.statement.value)
      if(form.elements.scope.value==='informative'&&candidate.acceptance.length)
        throw Error('informative では受入条件を適用できません。')
      const body=payload()
      find('[data-current-structure]').textContent=JSON.stringify({condition:body.condition,acceptance:body.acceptance},null,2)
      find('[data-parsed-structure]').textContent=JSON.stringify(candidate,null,2)
      structureCandidate=candidate;find('[data-parse-preview]').hidden=false;status.textContent=''
    }catch(error){status.textContent=error.message}
  }
  find('[data-apply-structure]').onclick=()=>{
    if(!structureCandidate||find('[data-parse-preview]').hidden)return
    checkpoint();restoring=true
    form.elements.condition.value=structureCandidate.condition
    find('[data-rows]').replaceChildren()
    for(const item of structureCandidate.acceptance){
      const row=addRow()
      for(const key of ['id','condition','expected','timing','observables','exceptions'])
        row.querySelector('[data-'+key+']').value=Array.isArray(item[key])?item[key].join(', '):item[key]
    }
    restoring=false
    invalidate();checkpoint()
    find('[data-conversion-status]').textContent='候補を適用しました。元の条件は「元に戻す」で復元できます。'
  }
  function payload(){
    const f=form.elements
    const acceptance=f.scope.value==='informative'?[]:Array.from(dialog.querySelectorAll('[data-row]'),row=>{
      const v=k=>row.querySelector('[data-'+k+']').value.trim()
      return {id:v('id'),condition:v('condition'),expected:v('expected'),timing:v('timing'),
        observables:list(v('observables')),exceptions:list(v('exceptions'))}
    })
    return {expectedSnapshotId:snapshot.snapshotId,profileId:snapshot.profileId,
      artifactId:file.id,contentHash:file.hash,span,id:f.id.value.trim(),title:f.title.value.trim(),
      statement:f.statement.value.trim(),scope:f.scope.value,parent:f.parent.value.trim()||null,
      condition:f.condition.value.trim(),acceptance,reason:f.reason.value.trim(),
      ...(f.revises.value?{revises:f.revises.value}:{})}
  }
  find('[data-preview]').onclick=()=>{
    if(!form.reportValidity())return
    const body=payload()
    if(store?.get(body.id)?.kind==='Requirement'){
      find('[data-status]').textContent='要求 ID が既存の要求と重複しています。';return
    }
    if(body.scope==='leaf'&&!body.acceptance.length){
      find('[data-status]').textContent='leaf には受入条件が必要です。';return
    }
    if(new Set(body.acceptance.map(item=>item.id)).size!==body.acceptance.length){
      find('[data-status]').textContent='受入条件 ID が重複しています。';return
    }
    find('[data-status]').textContent=''
    const summary=find('[data-preview-summary]'), panes=document.createElement('div')
    panes.style.cssText='display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px'
    for(const [label,value] of [['原文',quote],['登録する要求文',body.statement]]){
      const section=document.createElement('section'),title=document.createElement('strong'),content=document.createElement('p')
      title.textContent=label;content.textContent=value;content.style.whiteSpace='pre-wrap';section.append(title,content);panes.append(section)
    }
    summary.replaceChildren(panes)
    const provenance=document.createElement('p')
    provenance.textContent='原文 '+file.path+' · '+startLine+':'+startColumn+'–'+endLine+':'+endColumn+
      ' · snapshot '+snapshot.snapshotId+' · profile '+snapshot.profileId
    summary.append(provenance)
    const reviewNotes=document.createElement('section'), noteTitle=document.createElement('strong')
    noteTitle.textContent='確認事項'
    reviewNotes.append(noteTitle)
    const notes=[]
    if(!body.condition)notes.push('適用条件は未記録です。原文に条件があるか確認してください。')
    for(const item of body.acceptance){
      if(!item.timing)notes.push(item.id+' · 観測時点が未記録')
      if(!item.observables.length)notes.push(item.id+' · 観測対象が未記録')
      if(!item.exceptions.length)notes.push(item.id+' · 例外の記載なし。対象外か未確認かを確認してください。')
    }
    notes.push('要求文と受入条件が原文から支持されるか確認してください。RTLから期待値を補完しません。')
    for(const message of notes){const p=document.createElement('p');p.textContent=message;reviewNotes.append(p)}
    summary.append(reviewNotes)
    if(body.revises){
      const prior=store?.get(body.revises)
      if(prior?.kind!=='Requirement'){
        invalidate();find('[data-status]').textContent='改訂元を現在の版で確認できません。';return
      }
      const before={title:prior.title,statement:prior.statement,scope:prior.verificationScope,
        parent:prior.parent,condition:prior.applicability?.condition,acceptance:prior.acceptance||[]}
      const after={title:body.title,statement:body.statement,scope:body.scope,parent:body.parent,
        condition:body.condition,acceptance:body.acceptance}
      const section=document.createElement('section'), heading=document.createElement('h4')
      heading.textContent='改訂元 '+prior.id+' との差分';section.append(heading)
      for(const key of Object.keys(before)){
        const oldValue=JSON.stringify(before[key],null,2), newValue=JSON.stringify(after[key],null,2)
        if(oldValue===newValue)continue
        const title=document.createElement('strong'), old=document.createElement('pre'), next=document.createElement('pre')
        title.textContent=key+' · 変更前 / 草案';old.textContent=oldValue;next.textContent=newValue
        section.append(title,old,next)
      }
      summary.append(section)
    }
    for(const item of body.acceptance){
      const section=document.createElement('section'), title=document.createElement('h4'), details=document.createElement('dl')
      title.textContent=item.id
      for(const [label,value] of [['条件',item.condition],['期待結果',item.expected],['観測時点',item.timing],['観測信号',item.observables.join(', ')],['例外',item.exceptions.join(', ')]]){
        const term=document.createElement('dt'),description=document.createElement('dd');term.textContent=label
        description.textContent=value||'未記録';details.append(term,description)
      }
      section.append(title,details);summary.append(section)
    }
    summary.hidden=false;find('[data-preview-json]').hidden=false
    find('[data-preview-text]').textContent=JSON.stringify(body,null,2)
    ready=true
    find('[data-save]').disabled=!find('[data-confirm]').checked
  }
  function committed(){
    find('[data-status]').textContent='草案を保存しました。新版を開いてください。'
    ready=false;saved=true;clearTimeout(timer);recovery.clear();submission.clear();pendingSubmission=null
    checkButton.hidden=true
    for(const control of form.querySelectorAll('input,textarea,select,button'))
      if(!control.matches('[data-close],[data-reload],[data-next-source]'))control.disabled=true
    find('[data-saved-actions]').hidden=false
    find('[data-reload]').onclick=()=>location.reload()
    find('[data-next-source]').onclick=()=>{
      try{
        sessionStorage.setItem(continuationKey,JSON.stringify({projectId:snapshot.projectId,profileId:snapshot.profileId,
          snapshotId:snapshot.snapshotId,artifactId:file.id,hash:file.hash,line:endLine+1}))
        location.reload()
      }catch{find('[data-status]').textContent='位置を保持できません。新版を開いて原文を選択してください。'}
    }
    window.dispatchEvent(new Event('sael:draft-saved'))
  }
  async function reconcile(){
    if(!pendingSubmission)return 'none'
    let state='unknown'
    try{state=await checkSubmission(fetch,snapshot,pendingSubmission.target,pendingSubmission.requestId,controller.signal)}catch{}
    resetButton.hidden=state!=='not-found'
    if(state==='committed'){committed();return state}
    const messages={unknown:'保存状態を確認できません。接続を確認してください。',
      'not-found':'保存記録は見つかりません。同じ内容を再送できます。',
      stale:'版が変わりました。旧版の内容は自動再送しません。',
      conflict:'同じ要求 ID に別の記録があります。再送を停止しました。'}
    find('[data-status]').textContent=messages[state]||messages.unknown
    return state
  }
  checkButton.onclick=async()=>{
    checkButton.disabled=true
    try{await reconcile()}finally{checkButton.disabled=false}
  }
  resetButton.onclick=async()=>{
    resetButton.disabled=true
    try{
      if(await reconcile()!=='not-found')return
      if(form.elements.id.value.trim()!==pendingSubmission?.target){
        find('[data-status]').textContent='重複を防ぐため、前回と同じ要求 ID を指定してください。';return
      }
      if(!window.confirm('前回の送信が遅れて完了する可能性があります。同じ要求 ID のまま送信内容を修正しますか？'))return
      reviseSubmission=true;resetButton.hidden=true
      invalidate();find('[data-status]').textContent='入力を修正してから内容を確認してください。'
    }finally{resetButton.disabled=false}
  }
  form.onsubmit=async event=>{
    event.preventDefault()
    if(saving||!ready||!find('[data-confirm]').checked)return
    saving=true
    form.inert=true
    updateHistory()
    find('[data-save]').disabled=true
    try{
      const body=payload(), fingerprint=await submissionFingerprint(body)
      if(readPermissionSignal().aborted)return
      const firstAttempt=!pendingSubmission
      if(pendingSubmission){
        const state=await reconcile()
        if(readPermissionSignal().aborted)return
        if(state==='committed')return
        if(state!=='not-found')return
        if(pendingSubmission.fingerprint!==fingerprint&&reviseSubmission&&body.id===pendingSubmission.target){
          // Both writes retain the same target ID, so at most one can publish.
          pendingSubmission={requestId:crypto.randomUUID(),fingerprint,target:body.id}
          submission.write(pendingSubmission);reviseSubmission=false
        }else if(pendingSubmission.fingerprint!==fingerprint){
          find('[data-status]').textContent='未確認の送信と入力が異なります。元の内容を復元して照合してください。'
          return
        }
      }else{
        pendingSubmission={requestId:crypto.randomUUID(),fingerprint,target:body.id}
        submission.write(pendingSubmission)
      }
      flush();checkButton.hidden=false
      const response=await fetch('/api/v1/manual-requirements',{method:'POST',
        headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session,'X-SAEL-Confirm':'yes'},
        body:JSON.stringify({...body,requestId:pendingSubmission.requestId})})
      if(firstAttempt&&(response.status===400||response.status===422)){
        const error=await response.json().catch(()=>({}))
        submission.clear();pendingSubmission=null;checkButton.hidden=true;invalidate()
        find('[data-status]').textContent=error.message||'入力を確認してください。'
        return
      }
      if(!response.ok)throw Error(response.status===409?'版が変わりました。画面を再読み込みしてください。':'保存できませんでした。入力を確認してください。')
      committed()
    }catch(error){
      invalidate()
      if(pendingSubmission&&!readPermissionSignal().aborted){checkButton.hidden=false;await reconcile()}
      else find('[data-status]').textContent=error.message
    }
    finally{saving=false;form.inert=false;updateHistory()}
  }
  const changed=()=>!saved&&JSON.stringify(capture())!==JSON.stringify(initial)
  const beforeUnload=event=>{if(changed()||saving){event.preventDefault();event.returnValue=''}}
  const closePanel=document.createElement('section')
  closePanel.hidden=true;closePanel.setAttribute('aria-label','草案を閉じる方法')
  closePanel.innerHTML='<p>未保存の入力があります。このタブに保持するか、破棄してください。</p>'+
    '<button type="button" data-keep>このタブに保持して閉じる</button> '+
    '<button type="button" data-discard>入力を破棄して閉じる</button> '+
    '<button type="button" data-return>入力に戻る</button><p role="status"></p>'
  dialog.insertBefore(closePanel,form)
  function returnToForm(){
    closePanel.hidden=true;form.inert=false;find('[data-close]').focus()
  }
  closePanel.querySelector('[data-return]').onclick=returnToForm
  closePanel.querySelector('[data-keep]').onclick=()=>{
    if(!flush()){
      closePanel.querySelector('[role=status]').textContent='草案を保持できません。入力に戻ってください。';return
    }
    dialog.close()
  }
  closePanel.querySelector('[data-discard]').onclick=()=>{
    clearTimeout(timer);recovery.clear();dialog.close()
  }
  function close(){
    if(saving)return
    if(!closePanel.hidden){returnToForm();return}
    if(awaitingRecovery){dialog.close();return}
    if(changed()){
      closePanel.hidden=false;form.inert=true
      closePanel.querySelector('[data-keep]').focus();return
    }
    clearTimeout(timer);recovery.clear()
    dialog.close()
  }
  find('[data-close]').onclick=close
  dialog.addEventListener('cancel',event=>{event.preventDefault();close()})
  window.addEventListener('beforeunload',beforeUnload)
  window.addEventListener('pagehide',flush)
  dialog.onclose=()=>{clearTimeout(timer);window.removeEventListener('pagehide',flush);
    window.removeEventListener('beforeunload',beforeUnload);controller.abort();dialog.remove()}
  dialog.showModal()
}
