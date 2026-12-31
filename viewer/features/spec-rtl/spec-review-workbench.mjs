import {renderReviewHistory} from './spec-review-history.mjs'
import {createReviewDraftHistory} from './review-draft-history.mjs'
import {createReviewSessionMeasurement} from './review-session-measurement.mjs'
import {createReviewSessionDrafts, clearReviewSessionDrafts} from './review-session-drafts.mjs'
import {restoreDecisionFocus} from '../../components/accessibility.mjs'
import {mountComparisonLayout,workflowStep} from '../workflow/comparison-layout.mjs'
import {createReviewNavigation} from '../../components/review-navigation.mjs'
import {statusBadge} from '../../components/status-badge.mjs'
import {informationSection} from '../../components/information-priority.mjs'

export function setupSpecReview(button, {request, snapshot, getRequirement, openRevision}) {
  const dialog = document.createElement('dialog')
  dialog.className = 'decision-preview spec-review-dialog'
  dialog.innerHTML = `<header><strong>仕様レビュー</strong><button data-close>閉じる</button></header>
    <div class="spec-review-filters"><label>判断種類 <select data-kind></select></label>
    <label>状態 <select data-state><option value="all">全状態</option><option value="pending">未処理</option>
      <option value="on_hold">保留</option><option value="approved">承認</option><option value="rejected">却下</option>
      <option value="revision_requested">修正要求</option><option value="expired">失効</option></select></label>
    <label>優先度 <select data-priority><option value="all">全優先度</option><option>P0</option><option>P1</option>
      <option>P2</option><option>P3</option></select></label>
    <label>表示順 <select data-order><option value="source">原文順</option><option value="priority">優先度順</option></select></label></div>
    <p data-summary></p>
    <p data-status role="status"></p>
    <label><input type="checkbox" data-help checked> 操作の説明を表示</label>
    <p data-help-text>対象版を確認し、原文と要求を比較してから判断を記録してください。判断履歴は必要に応じて開けます。</p>
    <label><input type="checkbox" data-source-first> 原文を先に確認する</label>
    <button type="button" data-reveal hidden>要求と判断対象を表示</button>
    <button data-return hidden>記録した対象に戻る</button>
    <button data-restart>対象一覧を更新</button>
    <div class="spec-review-workspace">
      <aside class="spec-review-queue"><strong>レビュー対象</strong><section data-queue></section>
        <nav><button data-prev>前のページ</button><button data-next>次のページ</button>
        <button data-history-back disabled>探索前に戻る</button><button data-history-forward disabled>探索を進む</button></nav></aside>
      <div class="spec-review-main"><section data-detail></section>
    <form data-form>
      <label>判断 <select data-action>
        <option value="hold">保留</option><option value="approve">承認</option>
        <option value="reject">却下</option><option value="request_revision">修正要求</option>
        <option value="request_evidence">根拠追加要求</option>
      </select></label>
      <label>理由 <textarea data-reason maxlength="2000"></textarea></label>
      <div><button type="button" data-keep disabled>このタブのセッションに Draft を保持</button>
      <button type="button" data-restore hidden>保持した Draft を復元</button>
      <button type="button" data-discard disabled>この Draft を破棄</button></div>
      <div><button type="button" data-undo disabled>Draft を元に戻す</button>
      <button type="button" data-redo disabled>Draft をやり直す</button></div>
      <label><input type="checkbox" data-confirm> 対象版・原文・判断範囲を確認</label>
      <p data-blocker id="spec-review-save-reason"></p>
      <section data-leave-prompt hidden aria-label="未保存 Draft の移動確認">
        <p>未保存の判断があります。記録、破棄、または移動の取消を選択してください。記録には対象版と根拠の確認が必要です。</p>
        <button type="button" data-leave-save>記録して移動</button>
        <button type="button" data-leave-discard>破棄して移動</button>
        <button type="button" data-leave-cancel>移動を取消</button>
      </section>
      <section data-conflict hidden aria-label="判断の版競合">
        <strong>判断の版が競合しました</strong><pre data-conflict-detail></pre>
        <button type="button" data-rebase disabled>最新判断を確認して Draft を継続</button>
      </section>
      <button data-save data-action-variant="primary" disabled aria-describedby="spec-review-save-reason" aria-keyshortcuts="Control+Enter Meta+Enter">判断を記録</button>
      <button type="button" data-save-next data-action-variant="secondary" disabled aria-keyshortcuts="Control+Shift+Enter Meta+Shift+Enter">記録して次へ</button>
      <button type="button" data-next-unprocessed>次の未処理へ</button>
      <small>記録 Ctrl/⌘+Enter · 記録して次へ Ctrl/⌘+Shift+Enter</small>
    </form></div></div>`
  document.body.append(dialog)
  const el = name => dialog.querySelector('[data-' + name + ']')
  const measurement=createReviewSessionMeasurement()
  const measurePanel=document.createElement('details')
  measurePanel.innerHTML='<summary>連続レビュー評価</summary><button type="button" data-start>100件の計測を開始</button> '+
    '<button type="button" data-stop disabled>計測を停止</button> <button type="button" data-export disabled>集計を保存</button>'+
    '<output aria-live="polite"></output>'
  dialog.querySelector('header').after(measurePanel)
  const measureButton=name=>measurePanel.querySelector('[data-'+name+']')
  let measureListeners=null, finalMeasurement=null
  function showMeasurement(){
    const r=measurement.report()
    measurePanel.querySelector('output').textContent=' 完了 '+r.completed+'/100 · 中断 '+r.interrupted+
      ' · 判断 p95 '+(r.decisionMs.p95?.toFixed(1)??'—')+' ms · スクロール往復 '+r.scrollReversals+
      ' · フォーカス喪失 '+r.focusLoss+' · ポインター '+r.pointerDistancePx.toFixed(0)+' px'+
      ' · 再訪 '+r.revisits+' · 選択不一致 '+r.selectionMismatches
  }
  function stopMeasurement(){
    if(!measurement.active)return
    finalMeasurement=measurement.stop();measureListeners?.abort()
    measureButton('start').disabled=false;measureButton('stop').disabled=true;measureButton('export').disabled=false
    showMeasurement()
  }
  measureButton('start').onclick=()=>{
    measurement.start();measurement.select(selected?.obligation.id)
    finalMeasurement=null;measureListeners=new AbortController()
    const options={signal:measureListeners.signal}
    dialog.addEventListener('pointermove',e=>measurement.pointer(e.clientX,e.clientY),options)
    dialog.addEventListener('scroll',e=>{
      const pane=e.target
      if(pane instanceof HTMLElement){
        const name=['queue','detail','form'].find(name=>pane===el(name))
        if(name)measurement.scroll(name,pane.scrollTop)
      }
    },{...options,capture:true})
    window.addEventListener('blur',()=>{measurement.blur();showMeasurement()},options)
    measureButton('start').disabled=true;measureButton('stop').disabled=false;measureButton('export').disabled=true
    showMeasurement()
  }
  measureButton('stop').onclick=stopMeasurement
  measureButton('export').onclick=()=>{
    if(!finalMeasurement)return
    const url=URL.createObjectURL(new Blob([JSON.stringify(finalMeasurement,null,2)],{type:'application/json'}))
    const link=document.createElement('a');link.href=url;link.download='review-session-measurement.json';link.click()
    setTimeout(()=>URL.revokeObjectURL(url),1000)
  }
  dialog.addEventListener('close',stopMeasurement)
  let offset = 0, next = null, selected = null, page = null, generation = 0, previewGeneration = 0, busy = false
  const processedThisSession=new Set()
  const sessionCount=document.createElement('output')
  sessionCount.setAttribute('aria-live','polite')
  el('summary').after(sessionCount)
  const updateSessionCount=()=>{sessionCount.textContent='この画面で記録 '+processedThisSession.size+' 件'}
  updateSessionCount()
  let savedItem = null, queueId = null, previewController = null
  let split='horizontal', revealed=false, basisLoaded=false
  const drafts = new Map(), history = createReviewDraftHistory()
  let pendingPageNavigation=null, traversal=null
  for(const event of ['pointerdown','keydown'])
    dialog.addEventListener(event,()=>traversal?.abort(),{capture:true})
  function requestPageNavigation(action){
    if(!selected||!drafts.has(selected.obligation.id)){action();return}
    pendingPageNavigation=action
    el('leave-prompt').hidden=false
    el('leave-save').disabled=el('save').disabled
    el('leave-cancel').focus()
  }
  function clearPagePrompt(){
    const action=pendingPageNavigation
    pendingPageNavigation=null;el('leave-prompt').hidden=true
    return action
  }
  el('leave-cancel').onclick=()=>{clearPagePrompt();el('reason').focus()}
  el('leave-discard').onclick=()=>{
    const action=clearPagePrompt()
    if(!action||!selected)return
    discardCurrentDraft()
    action()
  }
  el('leave-save').onclick=async()=>{
    if(!pendingPageNavigation||el('save').disabled)return
    const action=pendingPageNavigation
    if(await saveDecision(false)){clearPagePrompt();action()}
  }
  const navigation = createReviewNavigation()
  const sessionDrafts = createReviewSessionDrafts(sessionStorage, snapshot)
  el('help').onchange=()=>{el('help-text').hidden=!el('help').checked}
  function location(){
    if(!selected)return null
    return {id:selected.obligation.id,offset,queueScroll:el('queue').scrollTop,
      detailScroll:el('detail').scrollTop}
  }
  function remember(){
    navigation.update(location())
  }
  function visit(){
    navigation.visit(location())
    updateNavigation()
  }
  function updateNavigation(){
    el('history-back').disabled=!navigation.canStep(-1)
    el('history-forward').disabled=!navigation.canStep(1)
  }
  async function stepHistory(delta){
    remember()
    const entry=navigation.step(delta)
    if(!entry)return
    if(offset!==entry.offset || !page?.items.some(i=>i.obligation.id===entry.id)){
      await load(entry.offset,entry.id,false)
    }else choose(page.items.find(i=>i.obligation.id===entry.id))
    if(selected?.obligation.id===entry.id){
      el('queue').scrollTop=entry.queueScroll
      el('detail').scrollTop=entry.detailScroll
      el('queue').querySelector('[aria-current="true"]')?.focus({preventScroll:true})
    }
    updateNavigation()
  }
  el('history-back').onclick=()=>stepHistory(-1)
  el('history-forward').onclick=()=>stepHistory(1)
  window.addEventListener('sael:permission-revoked', () => revokeAccess(), {once:true})
  let correctionOf = null
  let accessLost = false
  function revokeAccess() {
    if (accessLost) return
    accessLost = true
    generation++; previewGeneration++; previewController?.abort()
    drafts.clear(); history.clear(); clearReviewSessionDrafts(sessionStorage)
    selected = page = next = null
    dialog.close()
    dialog.replaceChildren()
    dialog.remove()
  }
  async function post(body) {
    const response = await request('/api/v1/spec-review', {
      method:'POST', headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
      body:JSON.stringify(body)
    })
    if (response.status === 401 || response.status === 403) {
      revokeAccess()
      throw Error('仕様レビューへのアクセス権限を確認できません。')
    }
    const data = await response.json()
    if (!response.ok) throw Object.assign(Error(data.message || '仕様レビューを取得できません'),{status:response.status})
    return data
  }
  function update() {
    if (accessLost) return
    el('save').disabled = busy || !selected || (el('source-first').checked&&!revealed) || !el('confirm').checked ||
      ((correctionOf !== null || el('action').value !== 'approve') && !el('reason').value.trim()) ||
      (el('action').value === 'approve' && !basisLoaded)
    el('keep').disabled = busy || !selected
    el('next-unprocessed').disabled = busy || !selected
    el('leave-save').disabled = el('save').disabled
    el('discard').disabled = busy || !selected || !drafts.has(selected.obligation.id) && !sessionDrafts.read(selected.obligation)
    for(const row of el('queue').querySelectorAll('button[data-obligation]')){
      const hasDraft=drafts.has(row.dataset.obligation)
      let badge=row.querySelector('[data-draft-badge]')
      if(hasDraft&&!badge){
        badge=document.createElement('span');badge.dataset.draftBadge='1';badge.textContent=' · Draft';row.append(badge)
      }else if(!hasDraft&&badge)badge.remove()
    }
    el('restore').hidden = !selected || !sessionDrafts.read(selected.obligation)
    el('restore').disabled = busy
    const reason = busy ? '記録処理中です。' : !selected ? '対象を選択してください。' :
      el('source-first').checked&&!revealed ? '原文確認後に要求と判断対象を表示してください。' :
      el('action').value === 'approve' && !basisLoaded ? '承認には原文根拠の取得と確認が必要です。' :
      (correctionOf !== null || el('action').value !== 'approve') && !el('reason').value.trim() ? '判断理由を入力してください。' :
      !el('confirm').checked ? '対象版・原文・判断範囲を確認してください。' : ''
    el('blocker').textContent = reason
    const availability = history.available(selected?.obligation.id)
    el('undo').disabled = busy || !availability.undo
    el('redo').disabled = busy || !availability.redo
    const index = page?.items.findIndex(item => item.obligation.id === selected?.obligation.id) ?? -1
    el('save-next').disabled = el('save').disabled || index < 0 ||
      (index === page.items.length - 1 && next === null)
  }
  function choose(item) {
    if(pendingPageNavigation&&!busy)clearPagePrompt()
    el('conflict').hidden=true;el('rebase').disabled=true
    measurement.select(item.obligation.id)
    if(measurement.active)showMeasurement()
    previewController?.abort()
    selected = item
    basisLoaded=false
    for (const row of el('queue').querySelectorAll('button[data-obligation]')) {
      const active = row.dataset.obligation === item.obligation.id
      row.tabIndex = active ? 0 : -1
      if (active) row.setAttribute('aria-current', 'true')
      else row.removeAttribute('aria-current')
    }
    correctionOf = null
    el('reason').placeholder = ''
    previewGeneration++
    const ob = item.obligation
    const detail = el('detail')
    detail.replaceChildren()
    const context=document.createElement('p')
    context.textContent='対象 '+ob.targetId+' · snapshot '+snapshot.snapshotId+' · 判断 v'+ob.version+
      ' · '+snapshot.profileId+' · '+ob.targetDigest+' '
    context.append(statusBadge(document, ({approved:'APPROVED',rejected:'REJECTED',
      expired:'STALE',on_hold:'DEFERRED',pending:'PENDING'})[ob.state] || 'UNKNOWN'))
    detail.append(informationSection(document,{level:'L0',label:'現在のレビュー対象',content:context}))
    const title = document.createElement('h3')
    title.textContent = ob.targetId + ' · ' + item.title
    const text = document.createElement('p')
    text.textContent = item.statement
    const state = document.createElement('p')
    state.textContent = ob.reviewKind + ' · v' + ob.version
    const panes=document.createElement('div'), requirementPane=document.createElement('section'), sourcePane=document.createElement('section')
    requirementPane.setAttribute('aria-label','要求と判断対象')
    sourcePane.setAttribute('aria-label','原文根拠')
    requirementPane.append(title,text,state)
    panes.append(sourcePane,requirementPane);detail.append(panes)
    mountComparisonLayout(document,panes,[sourcePane,requirementPane],{layoutKey:'spec-review',initial:split,onChange:value=>{split=value}})
    revealed=!el('source-first').checked
    requirementPane.hidden=!revealed
    el('reveal').hidden=revealed
    el('reveal').onclick=()=>{revealed=true;requirementPane.hidden=false;el('reveal').hidden=true;update()}
    el('source-first').onchange=()=>{
      revealed=!el('source-first').checked;requirementPane.hidden=!revealed;el('reveal').hidden=revealed
      el('confirm').checked=false;update()
    }
    const preview = document.createElement('pre')
    preview.setAttribute('aria-label', '原文抜粋')
    preview.style.cssText='margin:0 0 6px;padding:8px;min-height:2em;white-space:pre-wrap;overflow-wrap:anywhere;background:var(--bar);color:var(--text)'
    const shownAnchors=new Set(), checkedAnchors=new Set()
    function updateBasis(){
      basisLoaded=ob.expectedBasis.length>0&&ob.expectedBasis.every(id=>checkedAnchors.has(id))
      update()
    }
    async function excerpt(anchor) {
      const ticket = ++previewGeneration
      shownAnchors.delete(anchor.id);checkedAnchors.delete(anchor.id)
      const check=sourcePane.querySelector('[data-basis-check="'+CSS.escape(anchor.id)+'"]')
      if(check){check.disabled=true;check.checked=false}
      el('confirm').checked=false
      updateBasis()
      preview.textContent = '原文取得中…'
      try {
        const span = anchor.span
        const end = Math.min(span.endLine, span.startLine + 7)
        const path = [anchor.artifact, anchor.hash, span.startLine, span.startColumn,
          end, end === span.endLine ? span.endColumn : 1].join('/')
        previewController?.abort()
        const controller = previewController = new AbortController()
        const response = await request('/api/range/' + path, {signal:controller.signal})
        if (response.status === 401 || response.status === 403) {
          revokeAccess()
          return
        }
        if (!response.ok) throw Error('原文を取得できません')
        const result = await response.json()
        if (ticket === previewGeneration) {
          preview.textContent = result.text
          if(typeof result.text==='string'&&result.text.length>0)shownAnchors.add(anchor.id)
          else {shownAnchors.delete(anchor.id);checkedAnchors.delete(anchor.id)}
          const box=sourcePane.querySelector('[data-basis-check="'+CSS.escape(anchor.id)+'"]')
          if(box){box.disabled=!shownAnchors.has(anchor.id);box.checked=checkedAnchors.has(anchor.id)}
          updateBasis()
        }
      } catch (error) {
        if (ticket === previewGeneration) {
          preview.textContent = error.message
          shownAnchors.delete(anchor.id);checkedAnchors.delete(anchor.id)
          const box=sourcePane.querySelector('[data-basis-check="'+CSS.escape(anchor.id)+'"]')
          if(box){box.disabled=true;box.checked=false}
          updateBasis()
        }
      }
    }
    sourcePane.append(preview)
    for (const anchor of item.anchors) {
      const inspect = document.createElement('button')
      inspect.textContent = anchor.id + ' を比較'
      inspect.disabled = !anchor.hash
      inspect.onclick = () => excerpt(anchor)
      sourcePane.append(inspect)
      const label=document.createElement('label'), check=document.createElement('input')
      check.type='checkbox';check.disabled=true;check.dataset.basisCheck=anchor.id
      check.onchange=()=>{
        if(check.checked&&shownAnchors.has(anchor.id))checkedAnchors.add(anchor.id)
        else {check.checked=false;checkedAnchors.delete(anchor.id)}
        el('confirm').checked=false;updateBasis()
      }
      label.append(check,document.createTextNode(' '+anchor.id+' の原文を確認'))
      sourcePane.append(label)
      const jump = document.createElement('button')
      jump.textContent = anchor.id + ' · L' + anchor.span.startLine
      jump.onclick = () => {
        dialog.close()
        window.dispatchEvent(new CustomEvent('sael:source-jump', {detail:{
          artifact:anchor.artifact, span:anchor.span, search:true, relatedIds:[ob.targetId]
        }}))
      }
      sourcePane.append(jump)
      if(openRevision&&anchor.hash){
        const revise=document.createElement('button');revise.type='button'
        revise.textContent='この原文で改訂草案 · '+ob.targetId
        revise.onclick=async()=>{
          revise.disabled=true
          try{await openRevision(ob.targetId,anchor)}
          catch(error){el('status').textContent=error.message}
          finally{revise.disabled=false}
        }
        sourcePane.append(revise)
      }
    }
    renderReviewHistory(detail, ob, {post, snapshot, onCorrect: current => {
      correctionOf = current.version
      el('action').value = current.action || ({approved:'approve', rejected:'reject',
        revision_requested:'request_revision', on_hold:'hold'}[current.state] || 'hold')
      el('reason').value = ''
      el('confirm').checked = false
      el('reason').placeholder = 'v' + current.version + ' の訂正理由'
      el('reason').focus()
      recordDraft()
      update()
    }})
    if (item.anchors[0]?.hash) excerpt(item.anchors[0])
    else preview.textContent = '原文位置は未解決です。'
    const draft = drafts.get(ob.id)
    correctionOf = draft?.correctionOf ?? null
    el('action').value = draft?.action || 'hold'
    el('reason').value = draft?.reason ?? ob.reason ?? ''
    history.seed(ob.id, {action:el('action').value, reason:el('reason').value, correctionOf})
    el('confirm').checked = false
    update()
  }
  async function load(start = 0, preferredId = null, recordLocation = true) {
    if (accessLost) return
    const ticket = ++generation
    selected = null
    previewController?.abort(); previewGeneration++
    el('return').hidden = true
    el('detail').replaceChildren()
    el('queue').replaceChildren()
    el('status').textContent = '取得中…'
    update()
    try {
      const result = await post({operation:'page', snapshotId:snapshot.snapshotId,
        profileId:snapshot.profileId, kind:el('kind').value || 'source_quality', offset:start,
        state:el('state').value, priority:el('priority').value, order:el('order').value,
        ...(queueId ? {queueId} : {})})
      if (ticket !== generation) return
      page = result; offset = start; next = result.next; queueId = result.queueId || null
      if (!el('kind').options.length) {
        for (const kind of result.kinds) el('kind').add(new Option(kind, kind))
      }
      const counts = result.summary.counts
      el('summary').textContent = '対象版 ' + result.snapshotId + ' · ' + result.profileId + ' · ' +
        el('kind').value + ' · 登録要求の期待義務 ' + result.summary.denominator + ' 件（原文全体の分母は暫定） · ' +
        '未処理 ' + result.summary.unprocessedCount + ' / 保留 ' + counts.on_hold + ' / 承認 ' + counts.approved +
        ' / 却下 ' + counts.rejected + ' / 修正要求 ' + counts.revision_requested + ' / 失効 ' + counts.expired +
        ' · 承認未達 ' + (result.summary.denominator-counts.approved) +
        (result.summaryBasis==='queue_created'?' · キュー作成時の集計（対象一覧を更新すると再集計）':'')
      el('status').textContent = '現在の状態・優先度フィルター：' + result.total + ' 件'
      for (const item of result.items) {
        const row = document.createElement('button')
        row.textContent = item.obligation.priority + (item.prioritySource === 'default' ? '（既定）' : '') + ' · ' +
          item.obligation.targetId + ' · ' + item.title + ' · ' + item.obligation.state
        row.dataset.obligation = item.obligation.id
        row.tabIndex = -1
        row.onclick = () => {remember();choose(item);visit()}
        el('queue').append(row)
      }
      const initial = (preferredId && result.items.find(item => item.obligation.id === preferredId)) ||
        result.items.find(item => item.obligation.targetId === getRequirement?.()) || result.items[0]
      if (initial) choose(initial)
      if (initial && recordLocation) visit()
      el('prev').disabled = !offset
      el('next').disabled = next === null
      return true
    } catch (error) {
      if (ticket === generation) el('status').textContent = error.message
      return false
    }
  }
  el('queue').setAttribute('aria-label', '仕様レビュー対象一覧')
  el('queue').addEventListener('keydown', async event => {
    const row = event.target.closest('button[data-obligation]')
    if (!row || !page || event.isComposing || event.keyCode===229 || event.ctrlKey || event.metaKey || event.altKey ||
        !['ArrowUp','ArrowDown','Home','End','PageUp','PageDown'].includes(event.key)) return
    event.preventDefault()
    const index = page.items.findIndex(item => item.obligation.id === row.dataset.obligation)
    if (index < 0) return
    let destination = workflowStep(event,index,page.items.length) ?? index
    const backwards = event.key === 'PageUp' || (event.key === 'ArrowUp' && index === 0)
    const forwards = event.key === 'PageDown' || (event.key === 'ArrowDown' && index === page.items.length-1)
    if (backwards || forwards) {
      const start = backwards ? Math.max(0, offset - 50) : next
      if (start === null || start === offset) return
      requestPageNavigation(async()=>{
        remember()
        await load(start,null,false)
        if(accessLost||offset!==start||!page?.items.length)return
        choose(page.items[backwards?page.items.length-1:0]);visit()
        el('queue').querySelector('[aria-current="true"]')?.focus()
      })
      return
    }
    if (!page?.items[destination]) return
    remember()
    choose(page.items[destination])
    visit()
    el('queue').querySelector('[aria-current="true"]')?.focus()
  })
  function resetFilters(){queueId=null;navigation.reset();updateNavigation();load()}
  el('kind').onchange = resetFilters
  for (const name of ['state', 'priority', 'order']) el(name).onchange = resetFilters
  el('prev').onclick = () => {
    const destination=Math.max(0,offset-50)
    requestPageNavigation(()=>{remember();load(destination)})
  }
  el('next').onclick = () => {
    const destination=next
    if(destination!==null)requestPageNavigation(()=>{remember();load(destination)})
  }
  function unprocessed(item){return ['pending','on_hold','expired','revision_requested'].includes(item.obligation.state)}
  async function nextUnprocessed(originId){
    const index=page?.items.findIndex(item=>item.obligation.id===originId)??-1
    const item=page?.items.slice(index+1).find(unprocessed)
    if(item){remember();choose(item);visit();el('queue').querySelector('[aria-current="true"]')?.focus();return}
    traversal?.abort()
    const intent=traversal=new AbortController()
    try{
      let destination=next
      while(destination!==null&&!accessLost&&!intent.signal.aborted){
        await load(destination,null,false)
        if(accessLost||intent.signal.aborted||offset!==destination||!page)return
        const candidate=page.items.find(unprocessed)
        if(candidate){choose(candidate);visit();el('queue').querySelector('[aria-current="true"]')?.focus();return}
        const following=next
        if(following===null||following<=destination)break
        destination=following
      }
      if(!intent.signal.aborted)el('status').textContent='現在の位置より後に未処理の対象はありません。'
    }finally{if(traversal===intent)traversal=null}
  }
  el('next-unprocessed').onclick=()=>{
    const originId=selected?.obligation.id
    requestPageNavigation(()=>nextUnprocessed(originId))
  }
  dialog.addEventListener('close', () => { traversal?.abort();clearPagePrompt();previewController?.abort(); previewGeneration++; generation++ })
  el('close').onclick = () => dialog.close()
  el('restart').onclick = resetFilters
  el('return').onclick = () => {
    if (!savedItem) return
    choose(savedItem)
    el('status').textContent = '記録した対象を表示しています。現在のフィルター外です。'
  }
  function recordDraft() {
    if (!selected) return
    const value = {action:el('action').value, reason:el('reason').value, correctionOf}
    history.push(selected.obligation.id, value)
    drafts.set(selected.obligation.id, {...value, key:crypto.randomUUID()})
    el('confirm').checked = false
    update()
  }
  function moveDraft(direction) {
    if (!selected || busy) return
    const value = history.move(selected.obligation.id, direction)
    if (!value) return
    correctionOf = value.correctionOf
    el('action').value = value.action
    el('reason').value = value.reason
    el('reason').placeholder = correctionOf === null ? '' : 'v' + correctionOf + ' の訂正理由'
    drafts.set(selected.obligation.id, {...value, key:crypto.randomUUID()})
    el('confirm').checked = false
    update()
  }
  let composing = false
  el('form').addEventListener('compositionstart', () => { composing = true })
  el('form').addEventListener('compositionend', () => { composing = false; recordDraft() })
  el('form').oninput = event => {
    if (!composing && !event.isComposing && [el('action'), el('reason')].includes(event.target)) recordDraft()
  }
  el('keep').onclick = () => {
    if (!selected) return
    const value = {action:el('action').value, reason:el('reason').value, correctionOf}
    const saved=sessionDrafts.save(selected.obligation, value)
    if(saved&&!drafts.has(selected.obligation.id))drafts.set(selected.obligation.id,{...value,key:crypto.randomUUID()})
    el('status').textContent = saved
      ? 'Draft をこのタブのセッションに保持しました。' : 'Draft を保持できませんでした。'
    update()
  }
  function discardCurrentDraft(){
    if(!selected||busy)return
    const ob=selected.obligation
    drafts.delete(ob.id);history.remove(ob.id);sessionDrafts.remove(ob)
    correctionOf=null
    el('action').value='hold';el('reason').value=ob.reason??''
    el('reason').placeholder='';el('confirm').checked=false
    history.seed(ob.id,{action:el('action').value,reason:el('reason').value,correctionOf})
    el('status').textContent='この対象の Draft を破棄しました。'
    update()
  }
  el('discard').onclick = () => {
    if(!selected||busy||!confirm('この対象の入力と保持した Draft を破棄しますか？'))return
    discardCurrentDraft()
  }
  el('restore').onclick = () => {
    if (!selected) return
    const value = sessionDrafts.read(selected.obligation)
    if (!value || !confirm('現在の入力を保持した Draft で置き換えますか？')) return
    correctionOf = value.correctionOf
    el('action').value = value.action
    el('reason').value = value.reason
    el('reason').placeholder = correctionOf === null ? '' : 'v' + correctionOf + ' の訂正理由'
    recordDraft()
    el('status').textContent = '版を確認して Draft を復元しました。'
  }
  el('undo').onclick = () => moveDraft('undo')
  el('redo').onclick = () => moveDraft('redo')
  el('form').addEventListener('keydown', event => {
    if(event.defaultPrevented||composing||event.isComposing||event.keyCode===229||event.altKey||
       !(event.ctrlKey||event.metaKey))return
    if(event.key==='Enter'){
      event.preventDefault()
      if(!event.repeat){
        const button=el(event.shiftKey?'save-next':'save')
        if(!button.disabled)button.click()
      }
      return
    }
    if (composing || event.isComposing || !(event.ctrlKey || event.metaKey) || event.altKey) return
    const key = event.key.toLowerCase()
    const direction = key === 'z' ? (event.shiftKey ? 'redo' : 'undo') : key === 'y' ? 'redo' : null
    if (!direction || !history.available(selected?.obligation.id)[direction]) return
    event.preventDefault()
    moveDraft(direction)
  })
  el('confirm').onchange = update
  el('save-next').onclick = () => saveDecision(true)
  el('form').onsubmit = event => {
    event.preventDefault()
    saveDecision(false)
  }
  async function saveDecision(advance) {
    if (el('save').disabled || !selected) return false
    const origin = dialog.contains(document.activeElement) ? document.activeElement : null
    let moved = false
    const ob = selected.obligation, action = el('action').value
    const draft = drafts.get(ob.id) || {action, reason:el('reason').value, key:crypto.randomUUID()}
    drafts.set(ob.id, draft)
    busy = true; dialog.inert = true; update()
    try {
      const item = selected
      const decision = {snapshotId:snapshot.snapshotId, profileId:snapshot.profileId,
        targetId:ob.targetId, targetDigest:ob.targetDigest, kind:ob.reviewKind, version:ob.version,
        action, reason:el('reason').value, ...(correctionOf !== null ? {correctionOf} : {}),
        approvedScope:action === 'approve' ? [ob.reviewKind] : null,
        key:draft.key, confirmed:true}
      let recorded
      try{recorded=await post({operation:'write',decision})}
      catch(error){
        if(accessLost)throw error
        let receipt=null
        try{receipt=await post({operation:'receipt',decision})}catch{}
        if(receipt?.state!=='committed')throw Object.assign(
          Error(error.message+' · 同じ要求IDと Draft を保持しています。'),{status:error.status})
        recorded=receipt.decision
      }
      if(measurement.complete(ob.id)){
        showMeasurement()
        if(measurement.report().targetReached)stopMeasurement()
      }
      processedThisSession.add(ob.id);updateSessionCount()
      drafts.delete(ob.id); history.remove(ob.id); sessionDrafts.remove(ob)
      if (!dialog.open) return
      const recordedIndex = page?.items.findIndex(entry => entry.obligation.id === ob.id) ?? -1
      if (recordedIndex >= 0) page.items[recordedIndex] = {...page.items[recordedIndex], obligation:recorded}
      if (advance) {
        const originOffset=offset
        const eligible=entry=>unprocessed(entry)&&!processedThisSession.has(entry.obligation.id)
        let index=page?.items.findIndex(entry=>entry.obligation.id===ob.id)??-1
        let candidate=page?.items.slice(index+1).find(eligible)
        if(candidate){
          moved=true;remember();choose(candidate);visit()
          el('status').textContent='判断を記録しました。次の未処理対象を表示しています。'
          return
        }
        // Traverse the frozen queue once. Held decisions remain unresolved and
        // can be revisited explicitly, while this pass avoids processing them twice.
        remember()
        let destination=next
        while(destination!==null&&destination>offset){
          const loaded=await load(destination,null,false)
          if(accessLost)return true
          if(!loaded||offset!==destination){
            savedItem={...item,obligation:recorded};el('return').hidden=false
            el('status').textContent='判断は記録済みです。次の対象を取得できませんでした。'
            return true
          }
          candidate=page.items.find(eligible)
          if(candidate){
            moved=true;choose(candidate);visit()
            el('status').textContent='判断を記録しました。次の未処理対象を表示しています。'
            return
          }
          destination=next
        }
        if(offset!==originOffset)await load(originOffset,ob.id,false)
        else choose({...item,obligation:recorded})
        el('status').textContent='この連続処理の対象は終了しました。保留などの未解決項目は残件に含まれます。'
        return
      }
      const refreshed = await load(offset, ob.id, false)
      if (accessLost) return true
      if (!refreshed) {
        savedItem = {...item, obligation:recorded}
        el('return').hidden = false
        el('status').textContent = '判断は記録済みです。一覧の更新に失敗しました。'
        return true
      }
      el('status').textContent = '判断を記録しました。'
      if (el('state').value !== 'all' && el('state').value !== recorded.state) {
        savedItem = {...item, obligation:recorded}
        el('return').hidden = false
        el('status').textContent += ' 対象は現在のフィルターから外れました。'
      }
    } catch (error) {
      if (accessLost) return false
      el('status').textContent = error.message + ' · 入力を保持しています。'
      el('confirm').checked = false
      if(error.status===409)await showDecisionConflict(ob)
      return false
    } finally {
      busy = false; dialog.inert = false; update()
      const destination = moved ? el('queue').querySelector('[aria-current="true"]') : null
      restoreDecisionFocus(origin, el('status'), document, destination)
    }
    return true
  }
  async function showDecisionConflict(ob){
    const panel=el('conflict'), detail=el('conflict-detail'), rebase=el('rebase')
    panel.hidden=false;rebase.disabled=true
    detail.textContent='最新判断を取得中…'
    try{
      const result=await post({operation:'history',snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,
        targetId:ob.targetId,kind:ob.reviewKind,targetDigest:ob.targetDigest,before:null})
      if(selected?.obligation.id!==ob.id||accessLost)return
      const latest=result.items[0]
      if(!latest||latest.id!==ob.id||latest.targetDigest!==ob.targetDigest||latest.version<=ob.version){
        detail.textContent='同じ対象版の最新判断を確認できません。対象一覧を更新してください。';return
      }
      detail.textContent='表示時 v'+ob.version+' → 最新 v'+latest.version+' · '+latest.action+
        '\n最新理由: '+(latest.reason||'')+'\n入力中: '+el('action').value+' · '+el('reason').value
      rebase.disabled=false
      rebase.onclick=()=>{
        if(selected?.obligation.id!==ob.id||busy)return
        selected.obligation=latest
        const draft=drafts.get(ob.id)
        if(draft)drafts.set(ob.id,{...draft,correctionOf:latest.version,key:crypto.randomUUID()})
        panel.hidden=true
        choose(selected)
        el('status').textContent='最新判断を基準に Draft を保持しました。内容を確認してから記録してください。'
        update()
      }
    }catch{
      if(!accessLost)detail.textContent='最新判断を取得できません。版または権限を確認し、対象一覧を更新してください。'
    }
  }
  button.onclick = () => { processedThisSession.clear(); updateSessionCount(); dialog.showModal(); resetFilters() }
  dialog.showModal()
  load()
}
