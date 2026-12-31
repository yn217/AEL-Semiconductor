import {mountComparisonLayout,workflowStep} from '../workflow/comparison-layout.mjs'

const classification={
  missing_candidate:'不足候補', conflict_candidate:'矛盾候補', ambiguous:'曖昧',
  incomplete_search:'探索未完了', no_finding_candidate:'指摘なし候補',not_applicable_candidate:'対象外候補'
}
const stateLabel={done:'完了',pending:'待機',running:'処理中',blocked:'根拠不足',failed:'失敗',
  partial:'一部未完了',awaiting_human_review:'人による確認待ち'}
const statusOf=state=>stateLabel[state]||state||'未取得'
const sameSet=(a,b)=>a.size===b.size&&[...a].every(x=>b.has(x))
function difference(bundle){
  const {A=[],B=[]}=bundle.findings
  if(!A.length||!B.length)return (A.length?'A':'B')+' のみ'
  if(bundle.classificationDisagreement)return '分類差あり'
  const refs=rows=>new Set(rows.flatMap(f=>f.sourceAnchorRefs))
  if(!sameSet(refs(A),refs(B)))return '参照範囲が異なる'
  return null
}

// Read-only review. Decisions belong to the separate human review workflow.
export function setupAiSpecReview(button, {request, snapshot}) {
  const dialog = document.createElement('dialog')
  dialog.className = 'decision-preview spec-review-dialog ai-spec-review'
  dialog.setAttribute('aria-label','AI 仕様書レビュー')
  dialog.innerHTML = `<header><strong>AI 仕様書レビュー</strong><button data-close>閉じる</button></header>
    <p>AI の結果は候補です。正本と承認状態は変更されません。</p>
    <div class="spec-review-filters"><label>レビュー計画 <select data-plans></select></label>
      <button data-refresh>再取得</button><button data-before>前の対象</button>
      <span data-position></span><button data-after>次の対象</button></div>
    <p data-status role="status"></p>
    <div class="spec-review-workspace"><aside class="spec-review-queue">
      <strong>対象と観点</strong><label>いずれかの判定状態
      <select data-queue-state><option value="all">すべて</option><option value="pending">待機</option>
      <option value="running">処理中</option><option value="blocked">根拠不足</option>
      <option value="failed">失敗</option><option value="done">完了</option></select></label>
      <section data-queue aria-label="レビュー対象"></section>
      <nav><button data-prev>前へ</button><button data-next>次へ</button></nav></aside>
      <section class="spec-review-main" data-detail></section></div>`
  document.body.append(dialog)
  const el = name => dialog.querySelector('[data-' + name + ']')
  const node = (tag, text) => {
    const n = document.createElement(tag)
    n.textContent = text
    return n
  }
  const resume=node('button','AI 仕様書レビューに戻る')
  resume.className='ai-spec-resume';resume.hidden=true
  document.body.append(resume)
  let plan = '', offset = 0, next = null, generation = 0, requestController
  let targets=[],selected=-1,split='horizontal',reading=false,queueStatus=''
  let restore=null
  function begin(){
    requestController?.abort()
    requestController=new AbortController()
    return ++generation
  }
  async function get(params = {}) {
    const query = new URLSearchParams({snapshot: snapshot.snapshotId, profile: snapshot.profileId, ...params})
    const response = await request('/api/v1/ai-spec-review?' + query, {
      signal:requestController.signal,cache:'no-store',headers:{'X-SAEL-Session':snapshot.session||''}})
    const data = await response.json()
    if (!response.ok) throw Error(data.message || 'レビューを取得できません。')
    return data
  }
  function showError(error, ticket) {
    if (ticket === generation) el('status').textContent = error.message
  }
  function controls(){
    el('before').disabled=reading||selected<0||(selected===0&&offset===0)
    el('after').disabled=reading||selected<0||(selected===targets.length-1&&next===null)
    el('position').textContent=selected<0?'':(offset+selected+1)+' 対象目 · '+targets[selected].key.ruleId
    for(const [i,target] of targets.entries())target.button.setAttribute('aria-current',String(i===selected))
  }
  async function step(delta,focusRow=false){
    if(reading||selected<0)return
    const i=selected+delta
    if(i<0&&offset>0){offset=Math.max(0,offset-50);return loadPage(-1,focusRow)}
    if(i>=targets.length&&next!==null){offset=next;return loadPage(0,focusRow)}
    if(targets[i])return loadDetail(i,focusRow)
  }
  async function loadPage(initial=0,focusRow=false) {
    const ticket = begin()
    targets=[];selected=-1;reading=true;next=null;controls()
    el('detail').replaceChildren()
    el('queue').replaceChildren()
    el('prev').disabled = el('next').disabled = true
    if (!plan) {reading=false;return}
    el('status').textContent='レビュー対象を取得中…'
    try {
      const data = await get({plan, offset, state:el('queue-state').value})
      if (ticket !== generation) return
      if (data.state === 'stale') {
        el('status').textContent = '版または観点が変わったため、この計画は失効しています。'
        return
      }
      const queue = data.queue
      queueStatus = statusOf(queue.state) + ' · 全 '+queue.totalTargets+' 対象 · 表示 '+queue.filteredTargets+
        ' 対象 · A/B 合計 '+queue.total+' pass · 対象の pass '+(queue.filtered??queue.total)+' · ' +
        Object.entries(queue.counts).map(([s, n]) => statusOf(s) + ' ' + n).join(' · ')
      el('status').textContent=queueStatus
      const page = new Map()
      for (const item of queue.items) {
        if (!page.has(item.targetKey)) page.set(item.targetKey, {key: item.key, roles: []})
        page.get(item.targetKey).roles.push(item.role + ' ' + statusOf(item.state))
      }
      for (const [id, item] of page) {
        const row = node('button', item.key.targetId + ' · ' + item.key.ruleId)
        row.append(node('small',item.roles.join(' / ')))
        row.type = 'button'
        const index=targets.length
        targets.push({id,key:item.key,button:row})
        row.onclick = () => loadDetail(index)
        row.onkeydown=e=>{
          const dest=workflowStep(e,index,targets.length)
          if(dest===null)return
          e.preventDefault()
          if(dest!==index)loadDetail(dest,true)
          else if(e.key==='ArrowDown'||e.key==='ArrowUp')step(e.key==='ArrowDown'?1:-1,true)
        }
        el('queue').append(row)
      }
      next = queue.next
      el('prev').disabled = offset === 0
      el('next').disabled = next === null
      if(targets.length){
        const index=typeof initial==='string'?targets.findIndex(t=>t.id===initial):initial===-1?targets.length-1:initial
        if(index<0){
          restore=null
          el('status').textContent='以前の対象はこのページにありません。対象を選択してください。'
        }else await loadDetail(index,focusRow)
      }
    } catch (error) { showError(error, ticket) }
    finally{if(ticket===generation){reading=false;controls()}}
  }
  async function loadDetail(index,focusRow=false) {
    const {id:target,button:row}=targets[index]
    const ticket = begin()
    selected=index;reading=true;controls()
    row.scrollIntoView({block:'nearest'})
    if(focusRow)row.focus({preventScroll:true})
    el('detail').replaceChildren(node('p','原文と判断根拠を取得中…'))
    el('status').textContent=queueStatus
    try {
      const data = await get({plan, target})
      if (ticket !== generation) return
      if (data.state === 'stale') {
        el('detail').replaceChildren();el('status').textContent='レビュー計画が失効しています。'
        return
      }
      const detail = data.detail
      if(detail.plan.id!==plan||detail.plan.snapshotId!==snapshot.snapshotId||
        detail.plan.profileId!==snapshot.profileId||detail.key.keyId!==target)
        throw Error('対象または版が変わりました。計画を再取得してください。')
      const source = document.createElement('section')
      const candidates = document.createElement('section')
      const anchors=Object.keys(detail.anchors)
      const anchorIndex=new Map(anchors.map((id,i)=>[id,i]))
      const sourceTitle=node('h3','原文根拠'),text=node('pre',''),location=node('p','')
      const nav=node('nav',''),prev=node('button','前の根拠'),after=node('button','次の根拠')
      const number=node('span',''),jump=node('button','原文へ移動')
      source.setAttribute('aria-label','原文根拠');candidates.setAttribute('aria-label','独立判断の比較')
      nav.append(prev,number,after,jump);source.append(sourceTitle,nav,location,text)
      let anchorId=null
      function showAnchor(id){
        const i=anchorIndex.get(id),anchor=i===undefined?null:detail.anchors[id]
        anchorId=anchor?id:null
        number.textContent=anchor?(i+1)+' / '+anchors.length:'0 / '+anchors.length
        prev.disabled=!i;after.disabled=!anchors.length||i===anchors.length-1
        jump.disabled=typeof anchor?.text!=='string'
        location.textContent=anchor?id+' · '+anchor.artifactRef+' · L'+anchor.startLine+'–'+anchor.endLine:'原文根拠がありません。'
        text.textContent=anchor?.text??'対象版の原文を確認できません。'
        source.scrollTop=0;text.scrollTop=0
        for(const b of candidates.querySelectorAll('[data-anchor-ref]'))
          b.setAttribute('aria-pressed',String(b.dataset.anchorRef===anchorId))
      }
      prev.onclick=()=>showAnchor(anchors[anchorIndex.get(anchorId)-1])
      after.onclick=()=>showAnchor(anchors[(anchorIndex.get(anchorId)??-1)+1])
      jump.onclick=()=>{
        const anchor=detail.anchors[anchorId]
        if(typeof anchor?.text!=='string')return
        restore={target,anchorId,scroll:candidates.scrollTop,source:source.scrollTop,only:only.checked,shown}
        dialog.close()
        resume.hidden=false
        const {startLine,startColumn,endLine,endColumn}=anchor
        window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{
          artifact:anchor.artifactRef,hash:anchor.artifactHash,span:{startLine,startColumn,endLine,endColumn},search:true,
          sourceContext:{snapshotId:snapshot.snapshotId,profileId:snapshot.profileId}
        }}))
      }
      const only=node('input',''),filter=node('label',''),groups=node('div',''),more=node('button','続きを表示')
      only.type='checkbox';only.checked=restore?.target===target&&restore.only
      filter.append(only,' 片側・分類差・参照差のみ')
      const differences=detail.bundles.filter(difference)
      candidates.append(node('h3','独立判断 A / B · '+statusOf(detail.state)),
        node('p','照合単位 '+detail.bundles.length+' 件 · 差異 '+differences.length+' 件 · 一致しても承認は行いません。'),
        filter,groups,more)
      function findingCard(finding){
        const card=node('article','')
        card.append(node('strong',classification[finding.classification]||finding.classification),
          node('p',finding.rationale))
        if(finding.requestedClassification)card.append(node('p','当初の分類 · '+
          (classification[finding.requestedClassification]||finding.requestedClassification)))
        if(finding.counterexample)card.append(node('pre','反例 · '+JSON.stringify(finding.counterexample,null,2)))
        if(finding.alternativeInterpretations?.length)
          card.append(node('p','別解釈 · '+finding.alternativeInterpretations.join(' / ')))
        if(finding.missingUnits?.length)card.append(node('p','未取得 · '+finding.missingUnits.join(', ')))
        if(finding.searchScope){
          const scope=node('details','')
          scope.append(node('summary','探索範囲'),node('pre',JSON.stringify(finding.searchScope,null,2)))
          card.append(scope)
        }
        for(const id of finding.sourceAnchorRefs){
          const ref=node('button',id)
          ref.dataset.anchorRef=id;ref.disabled=!anchorIndex.has(id)
          ref.onclick=()=>showAnchor(id);ref.setAttribute('aria-pressed',String(id===anchorId))
          card.append(ref)
        }
        return card
      }
      let shown=0
      function appendGroups(limit=8){
        const list=only.checked?differences:detail.bundles
        if(!list.length)groups.append(node('p',only.checked?'この対象に該当する差異はありません。':'比較できる指摘は未取得です。'))
        const end=Math.min(list.length,shown+limit)
        for(;shown<end;shown++){
          const bundle=list[shown],heading=node('h4',(difference(bundle)||'分類・参照範囲が共通')+' · '+bundle.affectedRefs.join(' / '))
          const pair=node('div','');pair.className='ai-spec-pair'
          for(const role of ['A','B']){
            const side=detail.sides[role],column=node('div',''),findings=bundle.findings[role]||[]
            column.append(node('strong',role+' · '+statusOf(side.state)))
            if(!findings.length)column.append(node('p',side.state==='done'?'この対象範囲への報告なし':'判断を取得できていません。'))
            for(const f of findings)column.append(findingCard(f))
            pair.append(column)
          }
          groups.append(heading,pair)
        }
        more.hidden=shown>=list.length
        more.textContent='続きを表示 · '+shown+' / '+list.length
      }
      more.onclick=()=>appendGroups()
      only.onchange=()=>{groups.replaceChildren();shown=0;appendGroups()}
      const saved=restore?.target===target?restore:null
      restore=null
      appendGroups(saved?.shown||8)
      showAnchor([saved?.anchorId,detail.key.targetId,anchors[0]].find(id=>anchorIndex.has(id)))
      const layout = document.createElement('div')
      layout.className='ai-spec-panes'
      layout.append(source, candidates)
      el('detail').replaceChildren(layout)
      const modes=mountComparisonLayout(document,layout,[source,candidates],{layoutKey:'ai-spec-review',initial:split,onChange:v=>{split=v}})
      const scope=node('small',detail.key.targetId+' · '+snapshot.profileId+' · '+snapshot.snapshotId.slice(0,12))
      scope.title=snapshot.snapshotId
      modes.controls.append(scope)
      const history=node('details','')
      history.append(node('summary','試行履歴 '+detail.attempts.length+' 件 · '+detail.key.targetId+' · '+detail.key.ruleId))
      for(const a of detail.attempts)history.append(node('p',
        a.role+' #'+a.attempt+' · '+a.modelVersion+' / '+a.promptVersion+' · '+statusOf(a.state)))
      el('detail').append(history)
      if(saved){candidates.scrollTop=saved.scroll;source.scrollTop=saved.source}
    } catch (error) {
      if(ticket===generation)el('detail').replaceChildren(node('p','判断を表示できません。対象を選び直してください。'))
      showError(error, ticket)
    } finally {if(ticket===generation){reading=false;controls()}}
  }
  el('close').onclick = () => dialog.close()
  dialog.onclose=()=>{if(!dialog.open){generation++;requestController?.abort()}}
  el('before').onclick=()=>step(-1)
  el('after').onclick=()=>step(1)
  el('refresh').onclick=()=>loadPage(targets[selected]?.id??0)
  resume.onclick=()=>{
    resume.hidden=true
    if(!dialog.open)dialog.showModal()
    loadPage(restore?.target??0,true)
  }
  el('plans').onchange = () => { plan = el('plans').value; offset = 0; loadPage() }
  el('queue-state').onchange = () => { offset=0; loadPage() }
  el('prev').onclick = () => { offset = Math.max(0, offset - 50); loadPage() }
  el('next').onclick = () => { if (next !== null) { offset = next; loadPage() } }
  button.onclick = async () => {
    if(!resume.hidden){resume.click();return}
    if (!dialog.open) dialog.showModal()
    const ticket = begin()
    targets=[];selected=-1;reading=true;controls()
    el('detail').replaceChildren();el('queue').replaceChildren();el('plans').replaceChildren()
    el('prev').disabled=el('next').disabled=el('refresh').disabled=true
    el('status').textContent='レビュー計画を取得中…'
    try {
      const data = await get()
      if (ticket !== generation) return
      el('plans').replaceChildren()
      for (const item of data.plans) {
        const option = node('option', item.plan.id + (item.stale ? ' · stale' : ''))
        option.value = item.plan.id
        el('plans').append(option)
      }
      plan = el('plans').value
      offset = 0
      if (!plan) {
        el('queue').replaceChildren()
        el('detail').replaceChildren()
        el('status').textContent = '保存されたレビュー計画はありません。'
      } else {el('refresh').disabled=false;await loadPage()}
    } catch (error) { showError(error, ticket) }
  }
  return dialog
}
