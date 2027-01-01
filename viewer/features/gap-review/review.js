import {request as fetch} from '../../services/connection.mjs'
import {createRangeReader,mapConcurrent,readRangePreview} from '../../services/range-reader.mjs'
import {reconcileRanges} from './review-ranges.mjs'
import {createReviewHolds} from './review-holds.mjs'
import {traceCandidateDiff} from './trace-candidate-diff.mjs'
import {bindResultListNavigation} from '../../components/result-list-navigation.mjs'
import {matchesGroupPreview,confirmedGroupIds} from './group-preview.mjs'
// The server checks the snapshot and target digest again under its write lock.
const states = {proposed:'候補', reproposed:'再提案', approved:'承認済み', rejected:'却下', deferred:'保留', stale:'要再確認', invalid:'欠損'}
const endpoint = e => [e.id, e.fieldId].filter(Boolean).join('/')
const uid = prefix => prefix + '-' + crypto.randomUUID().toUpperCase()

// A conflict is a definitive rejection even if the subsequent read fails.
export async function readReviewConflictSnapshot(fetcher){
  const response=await fetcher('/api/snapshot')
  if(!response.ok)throw Error('最新版を取得できません。')
  const latest=await response.json()
  if(typeof latest?.snapshotId!=='string'||!latest.snapshotId||!Array.isArray(latest.records))
    throw Error('最新版の形式を確認できません。')
  return latest
}

export function reviewQueueExport(snapshotId,profileId,records){
  return JSON.stringify({expectedSnapshotId:snapshotId,profileId,records},null,2)
}

// Never jump using a previous version's coordinates or an unresolved anchor.
export function reviewSourceDestination(current,anchor,file){
  if(!current?.resolved||!current.artifactId||!current.hash||!anchor||anchor.valid===false||
    anchor.artifact!==current.artifactId||!anchor.snapshot?.span||file?.id!==current.artifactId||file.hash!==current.hash)return null
  return {artifact:file.id,hash:file.hash,span:anchor.snapshot.span,search:true}
}

function add(parent, tag, text) {
  const el = document.createElement(tag)
  el.textContent = text
  parent.append(el)
  return el
}

async function makeAnchor(file, input, page, extract) {
  const match = /^(\d+):(\d+)-(\d+):(\d+)$/.exec(input)
  if (!match) throw Error('新規範囲は 26:3-26:46 の形式で指定してください。')
  const [startLine, startColumn, endLine, endColumn] = match.slice(1).map(Number)
  const span = {startLine, startColumn, endLine, endColumn}
  const sample = await extract(file, span, page)
  const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(sample))
  const textHash = Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2,'0')).join('')
  const id = uid('ANC')
  return {schemaVersion:1, id, title:file.path + ' ' + input, kind:'Anchor', revision:1,
    lifecycle:'draft', owner:'local', artifact:file.id, anchorKind:'range',
    locator:{type:'range', textHash}, snapshot:{contentHash:file.hash, span}}
}

export function setupReview(snapshot, getCurrent, db, getSelection, navigateRequirement=async()=>{}, captureSelection=()=>null) {
  const {records, profileId, snapshotId, session, page} = snapshot
  const dialog = document.createElement('dialog')
  dialog.id = 'review-dialog'
  dialog.setAttribute('aria-label','関連付けのレビューと提案')
  dialog.innerHTML = `
    <div id="review-resize" role="separator" aria-label="レビュー領域の高さ"
      aria-orientation="horizontal" tabindex="0"></div>
    <div class="review-head"><strong>関連付けのレビュー</strong><small id="review-owner" role="status"></small><small id="review-version"></small>
      <button id="review-close">閉じる　Esc</button>
      <div id="review-status" role="status" aria-live="polite"></div></div>
    <p id="review-source-context" hidden></p>
    <button id="review-capture" type="button">現在の原文選択を取得</button>
    <div class="review-bar"><select id="review-target" aria-label="対象リンク"></select>
      <button id="review-new">関連付けを提案</button></div>
    <div class="review-bar"><label>候補を絞込 <input id="review-filter" type="search" placeholder="ID・種別・状態"></label>
      <button id="review-global">全要求の候補</button><button id="review-hold" title="理由欄に保留理由を入力してください">理由付きで保留</button><button id="review-held">保留一覧</button></div>
    <section id="review-global-list" hidden>
      <label>要求・ID・担当・理由 <input id="review-global-query" type="search"></label>
      <label>状態 <select id="review-global-state"><option value="proposed">候補</option>
        <option value="reproposed">再提案</option><option value="deferred">保留</option>
        <option value="stale">要再確認</option><option value="invalid">欠損</option>
        <option value="approved">承認済み</option><option value="rejected">却下</option>
        <option value="all">すべて</option></select></label>
      <label>対象種別 <select id="review-global-kind"><option value="Trace">関連付け</option>
        <option value="all">要求・検証義務・免除</option><option value="Requirement">要求</option>
        <option value="VerificationObligation">検証義務</option><option value="Waiver">免除</option></select></label>
      <button id="review-global-refresh">候補一覧を更新</button>
      <div id="review-global-items" tabindex="-1" aria-label="レビュー候補一覧"></div>
      <button id="review-global-target-prev">一覧内の前の対象を確認</button>
      <button id="review-global-target-next">一覧内の次の対象を確認</button>
      <button id="review-global-prev">前へ</button><small id="review-global-count"></small>
      <button id="review-global-next">次へ</button>
    </section>
    <div id="review-held-list" hidden></div>
    <div id="review-verified-pages" hidden>
      <button id="review-verified-prev">前の検証Trace</button>
      <small id="review-verified-count"></small>
      <button id="review-verified-next">次の検証Trace</button>
    </div>
    <div id="review-fields" hidden>
      <label>関係 <select id="review-relation">
        <option value="implemented_by">実装 · RTL</option>
        <option value="verified_by">検証 · パターン / SVA</option>
        <option value="observed_by">観測 · チェックポイント</option>
        <option value="realized_by">刺激 · テストコード</option>
      </select></label>
      <label>起点 <select id="review-from"></select></label>
      <label>関連先を検索 <input id="review-destination-search" type="search" placeholder="ID・名称の語頭"></label>
      <label>関連先 <select id="review-to"></select></label>
      <label>役割 <input id="review-role" type="text"></label>
      <div id="review-ranges">
        <label>範囲を検索 <input id="review-anchor-search" type="search" placeholder="ID・行番号"></label>
        <label>既存の範囲（複数選択可）<select id="review-anchors" multiple size="4"></select></label>
        <button id="review-anchor-more" type="button">範囲をさらに表示</button>
        <label>新規範囲（行:列-行:列、末尾を含めず、複数は改行）<textarea id="review-spans" rows="2" placeholder="26:3-26:46"></textarea></label>
        <div id="review-range-order" aria-label="範囲の順序と役割"></div>
      </div>
      <button id="review-preview-button">保存内容をプレビュー</button>
    </div>
    <div id="review-preview"></div>
    <details id="review-history"><summary>レビュー履歴</summary></details>
    <label>保留理由の入力補助 <select id="review-reason-template"><option value="">選択してください</option><option>原文の根拠が不足しています</option><option>対象の版を確認する必要があります</option><option>検証結果の確認が必要です</option></select></label>
    <label>理由（必須）<textarea id="review-reason" rows="2"></textarea></label>
    <label><input type="checkbox" id="review-confirm"> 対象・版・理由を確認しました。関連の承認と機能検証の合否は別です。</label>
    <button id="review-group-add" disabled>確認済み対象をグループに追加</button>
    <section id="review-group" hidden><strong>グループ承認対象</strong><div id="review-group-items"></div>
      <button id="review-group-clear">グループ草案を破棄</button><label><input type="checkbox" id="review-group-clear-confirm"> 草案の破棄を確認</label>
      <label>抜取 seed <input id="review-sample-seed" maxlength="128"></label>
      <label>抜取件数 <input id="review-sample-size" type="number" min="1" max="100" value="1"></label>
      <button id="review-sample-preview">抜取対象を確認</button><button id="review-sample-clear">全件に戻す</button>
      <p id="review-sample-status" role="status"></p>
      <button id="review-group-preview">対象と版をサーバーで確認</button>
      <div id="review-group-preview-result" role="status"></div>
      <label><input type="checkbox" id="review-group-confirm"> <span id="review-group-confirm-label">表示された全対象と理由を確認しました。</span></label>
      <button id="review-group-save" disabled>全対象を承認</button></section>
    <div class="review-actions">
      <button id="review-approve">承認する</button><button id="review-approve-next" hidden>承認して次へ</button><button id="review-reject">却下する</button>
      <button id="review-save" hidden>草案を保存</button>
      <button id="review-queue" hidden>保存待ちに追加</button>
      <button id="review-reload" hidden>最新版を読み込む</button>
    </div>
    <section id="review-batch" hidden>
      <strong>関連付けの保存待ち</strong><div id="review-batch-list"></div>
  <button id="review-batch-export" type="button">保存待ち草案を表示・コピー</button>
  <textarea id="review-batch-export-text" aria-label="保存待ち草案の JSON" readonly hidden></textarea>
      <label><input type="checkbox" id="review-batch-confirm"> 保存待ちの全草案を確認しました。</label>
      <button id="review-batch-save">まとめて保存</button>
    </section>`
  document.body.append(dialog)
  const el = key => dialog.querySelector('#review-' + key)
  const handle=el('resize')
  let dockHeight=0
  function resizeDock(height){
    const max=Math.max(120,Math.round(innerHeight*.58)), min=Math.min(140,max)
    dockHeight=Math.max(min,Math.min(max,Math.round(height)))
    dialog.style.setProperty('--review-height',dockHeight+'px')
    handle.setAttribute('aria-valuemin',String(min))
    handle.setAttribute('aria-valuemax',String(max))
    handle.setAttribute('aria-valuenow',String(dockHeight))
  }
  resizeDock(innerHeight*.32)
  handle.onpointerdown=event=>{event.preventDefault();handle.setPointerCapture(event.pointerId)}
  handle.onpointermove=event=>{
    if(handle.hasPointerCapture(event.pointerId))resizeDock(dialog.getBoundingClientRect().bottom-event.clientY)
  }
  handle.onkeydown=event=>{
    if(!['ArrowUp','ArrowDown','Home','End'].includes(event.key))return
    event.preventDefault()
    resizeDock(event.key==='Home'?Number(handle.getAttribute('aria-valuemin')):
      event.key==='End'?Number(handle.getAttribute('aria-valuemax')):dockHeight+(event.key==='ArrowUp'?24:-24))
  }
  window.addEventListener('resize',()=>resizeDock(dockHeight))
  function updateOwner(){
    const selected=getCurrent()
    el('owner').textContent=current?'対象 '+current.id+
      (selected&&selected.id!==current.id?' · 比較中 '+selected.id:''):''
  }
  function showDock(){updateOwner();dialog.show()}
  window.addEventListener('sael:requirement-change',()=>{if(dialog.open)updateOwner()})
  const target = el('target'), preview = el('preview'), history = el('history')
  const reason = el('reason'), confirm = el('confirm'), status = el('status')
  function nextReviewTarget(){
    const rows=[...el('global-items').querySelectorAll('button[data-trace-id]')]
    const index=rows.findIndex(b=>b.dataset.traceId===pending?.id)
    const next=index>=0?rows[index+1]:null
    return next?{id:next.dataset.traceId,sourceId:next.dataset.sourceId,kind:next.dataset.kind||'Trace'}:null
  }
  function moveQueueTarget(delta){
    if(writing||frozen)return
    const rows=[...el('global-items').querySelectorAll('button[data-trace-id]')]
    const index=rows.findIndex(b=>b.dataset.traceId===target.value)
    if(index<0){status.textContent='一覧から対象を選択してください。';return}
    const next=rows[index+delta]
    if(!next){status.textContent='このページの端です。ページを切り替えてください。';return}
    next.click()
  }
  el('global-target-prev').onclick=()=>moveQueueTarget(-1)
  el('global-target-next').onclick=()=>moveQueueTarget(1)
  const group=new Map(),groupDetails=new Map()
  let samplePlan=null,sampleVersion=0,groupPreview=null,previewVersion=0
  const confirmedTargets=new Set()
  function clearGroupPreview(){confirmedTargets.clear();groupPreview=null;previewVersion++;el('group-preview-result').replaceChildren();el('group-confirm').checked=false;el('group-save').disabled=true}
  function syncGroupScope(){
    const count=samplePlan?.ids.length
    el('group-save').textContent=count?'抽出対象 '+count+' 件を承認':'全対象を承認'
    el('group-confirm-label').textContent=count
      ?'抽出対象 '+count+' 件の原文・版・理由を確認しました。非抽出対象は承認しません。'
      :'表示された全対象と理由を確認しました。'
  }
  function groupRequest(){
    const reviews=samplePlan?samplePlan.ids.map(id=>group.get(id)):[...group.values()]
    return {expectedSnapshotId:snapshotId,profileId,reviews,confirmedIds:reviews.map(r=>r.targetId),
      ...(samplePlan?{sampleAudit:{seed:samplePlan.seed,size:samplePlan.size,population:samplePlan.population}}:{})}
  }
  function clearSample(){clearGroupPreview();samplePlan=null;syncGroupScope();sampleVersion++;el('sample-status').textContent='';el('group-confirm').checked=false;el('group-save').disabled=true
    for(const badge of el('group-items').querySelectorAll('[data-sample-badge]'))badge.textContent=''}
  el('sample-seed').oninput=el('sample-size').oninput=clearSample
  el('sample-clear').onclick=clearSample
  el('sample-preview').onclick=async()=>{
    clearSample();const version=sampleVersion,seed=el('sample-seed').value,size=Number(el('sample-size').value)
    if(!seed||!Number.isInteger(size)||size<1||size>group.size){el('sample-status').textContent='seed と有効な件数を入力してください。';return}
    const population=[...group.values()].map(m=>({id:m.targetId,digest:m.targetDigest}))
    try{
      const ranked=await Promise.all(population.map(async p=>{
        const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(seed+'\n'+p.id))
        return {id:p.id,rank:[...new Uint8Array(bytes)].map(b=>b.toString(16).padStart(2,'0')).join('')}
      }))
      if(version!==sampleVersion)return
      ranked.sort((a,b)=>a.rank<b.rank?-1:a.rank>b.rank?1:a.id<b.id?-1:1)
      const ids=ranked.slice(0,size).map(p=>p.id)
      samplePlan={seed,size,population,ids};syncGroupScope();el('sample-status').textContent='抽出 '+size+'/'+population.length+' · '+ids.join(', ')+'。非抽出は承認しません。'
      for(const badge of el('group-items').querySelectorAll('[data-sample-badge]'))
        badge.textContent=ids.includes(badge.dataset.sampleBadge)?' [抽出対象] ':' [対象外・承認なし] '
    }catch(e){el('sample-status').textContent='抜取計算を利用できません。'}
  }
  function renderGroup(){
    clearSample()
    el('group-clear-confirm').checked=false;el('group-clear').disabled=true
    const list=el('group-items');list.replaceChildren();el('group').hidden=!group.size
    for(const [id,m] of group){const detail=groupDetails.get(id)
      const row=add(list,'p',id+' · '+(detail?.caption||'')+' · '+m.targetDigest+' ')
      const badge=add(row,'span','');badge.dataset.sampleBadge=id
      const label=add(row,'label','判断理由 '),editor=add(label,'input','')
      editor.value=m.reason;editor.maxLength=2000
      editor.oninput=()=>{m.reason=editor.value;clearGroupPreview()}
      const revisit=add(row,'button','対象を再確認');revisit.onclick=()=>{
        el('group-confirm').checked=false;el('group-save').disabled=true
        selectTrace(id,id,detail?.sourceId||null,detail?.kind||'Trace')
      }
      const remove=add(row,'button','削除');remove.onclick=()=>{group.delete(id);groupDetails.delete(id);renderGroup()}}
    el('group-confirm').checked=false;el('group-save').disabled=true
  }
  el('group-clear-confirm').onchange=()=>{el('group-clear').disabled=!el('group-clear-confirm').checked||writing||frozen||!group.size}
  el('group-clear').onclick=()=>{
    if(writing||frozen||!el('group-clear-confirm').checked)return
    group.clear();groupDetails.clear();renderGroup();update();status.textContent='グループ草案を破棄しました。保存済み判断は変更していません。'
  }
  el('group-add').onclick=()=>{
    if(!pending?.canApprove||!confirm.checked||!reason.value.trim()||writing||frozen||revisionSourceStale||group.size>=100)return
    const signature=JSON.stringify([pending.kind,pending.relation??null,pending.role??null])
    if([...groupDetails.values()].some(d=>d.signature!==signature)){
      status.textContent='グループには同じ種別・関係・役割の対象を追加してください。';return
    }
    group.set(pending.id,{targetId:pending.id,targetDigest:pending.targetDigest,decision:'approved',reason:reason.value.trim()})
    groupDetails.set(pending.id,{signature,kind:pending.kind,sourceId:pending.from?.id,
      caption:[pending.kind,pending.relation,pending.from?.id,pending.to?.id].filter(Boolean).join(' → ')})
    renderGroup();confirm.checked=false;update()
  }
  el('group-preview').onclick=async()=>{
    if(writing||frozen||!group.size||groupRequest().reviews.some(m=>!m.reason.trim()))return
    clearGroupPreview();const version=previewVersion,body=JSON.stringify(groupRequest())
    try{
      const res=await fetch('/api/v1/review-group-preview',{method:'POST',headers:{'Content-Type':'application/json','X-SAEL-Session':session,'X-SAEL-Confirm':'yes'},body})
      const result=await res.json()
      if(version!==previewVersion||body!==JSON.stringify(groupRequest()))return
      if(!res.ok)throw Error(result.message||'対象を確認できません。最新版を確認してください。')
      if(result.data?.eligible===false){
        const panel=el('group-preview-result')
        add(panel,'p','同等性を確認できないため承認できません。先頭対象との差分を確認し、個別にレビューしてください。')
        for(const d of result.data.differences||[])add(panel,'p',d.id+' · '+d.fields.join(', '))
        return
      }
      if(!matchesGroupPreview(JSON.parse(body),result))throw Error('確認対象または版が一致しません。再確認してください。')
      groupPreview={digest:result.data.previewDigest,body}
      const panel=el('group-preview-result');add(panel,'p','確認対象 '+result.data.targets.length+' 件'+
        (samplePlan?' / 母集団 '+samplePlan.population.length+' 件（非抽出は承認なし）':'')+' · '+groupPreview.digest)
      for(const t of result.data.targets){
        const row=add(panel,'section','')
        add(row,'p',t.id+' · '+(t.title||'')+' · '+t.digest+' · 前回 '+(t.previousReviewId||'なし'))
        const label=add(row,'label','この対象の原文・版・根拠を確認した ')
        const check=document.createElement('input');check.type='checkbox';label.prepend(check)
        check.onchange=()=>{
          if(check.checked)confirmedTargets.add(t.id);else confirmedTargets.delete(t.id)
          el('group-save').disabled=!el('group-confirm').checked||!confirmedGroupIds(result.data.targets,confirmedTargets)||writing||frozen
        }
        add(row,'p','根拠・接続先: '+(t.references||[]).join(', ')+' · 判断理由: '+t.reason)
      }
    }catch(e){if(version===previewVersion)el('group-preview-result').textContent=e.message}
  }
  el('group-confirm').onchange=()=>{el('group-save').disabled=!el('group-confirm').checked||!groupPreview||!confirmedGroupIds(groupRequest().reviews.map(r=>({id:r.targetId})),confirmedTargets)||!group.size||groupRequest().reviews.some(m=>!m.reason.trim())||writing||frozen}
  el('group-save').onclick=async()=>{
    if(writing||frozen||!group.size||!groupPreview||!confirmedGroupIds(groupRequest().reviews.map(r=>({id:r.targetId})),confirmedTargets)||groupPreview.body!==JSON.stringify(groupRequest())||!el('group-confirm').checked||groupRequest().reviews.some(m=>!m.reason.trim()))return
    writing=true;update()
    try{
      const res=await fetch('/api/v1/reviews',{method:'POST',headers:{'Content-Type':'application/json','X-SAEL-Session':session,'X-SAEL-Confirm':'yes'},
        body:JSON.stringify({...groupRequest(),confirmedIds:confirmedGroupIds(groupRequest().reviews.map(r=>({id:r.targetId})),confirmedTargets),previewDigest:groupPreview.digest})})
      if(!res.ok)throw Error('グループ承認を保存できません。版を再確認してください。')
      group.clear();groupDetails.clear();renderGroup();frozen=true;status.textContent='グループ承認を保存しました。最新版を読み込んでください。'
    }catch(e){status.textContent=e.message;clearGroupPreview()}
    finally{writing=false;update()}
  }
  el('reason-template').onchange = () => {
    const picker=el('reason-template')
    if(picker.value&&!reason.value.trim()){reason.value=picker.value;confirm.checked=false;update()}
    picker.value=''
  }
  const fields = el('fields'), relation = el('relation'), from = el('from'), to = el('to')
  const anchors = el('anchors'), spans = el('spans')
  let rangeDrafts=[]
  function syncRanges() {
    rangeDrafts=reconcileRanges(rangeDrafts,Array.from(anchors.selectedOptions,o=>o.value),
      spans.value.trim().split(/\s+/).filter(Boolean))
  }
  function showRangeOrder() {
    const list=el('range-order');list.replaceChildren()
    rangeDrafts.forEach((item,index)=>{
      const row=add(list,'div','');row.className='review-range-row'
      add(row,'span',item.key.slice(item.key.indexOf(':')+1))
      const role=document.createElement('input');role.type='text';role.placeholder=el('role').value
      role.value=item.role??'';role.setAttribute('aria-label','範囲 '+(index+1)+' の役割')
      role.oninput=()=>{item.role=role.value};row.append(role)
      for(const [delta,label] of [[-1,'上へ'],[1,'下へ']]){
        const button=add(row,'button',label);button.type='button'
        button.disabled=index+delta<0||index+delta>=rangeDrafts.length
        button.onclick=()=>{
          const next=index+delta
          ;[rangeDrafts[index],rangeDrafts[next]]=[rangeDrafts[next],rangeDrafts[index]]
          reset();showRangeOrder()
        }
      }
    })
  }
  function refreshRangeOrder(){reset();syncRanges();showRangeOrder()}
  anchors.onchange=refreshRangeOrder
  // Update the range rows while typing. A blur-time layout change can move
  // the preview button between pointerdown and click.
  spans.oninput=refreshRangeOrder
  let current, related, pending, generation = 0, writing = false, frozen = false, revisionOf=null, revisionBase=null
  let readController=new AbortController()
  let extract=createRangeReader(readController.signal)
  let proposalMode = false, revisionSourceStale = false
  let relocationTrace=null, relocationTicket=0, relocationChoices=new Map()
  let verifiedRequest=0, verifiedGroup=null, verifiedOwner=null
  function resetVerifiedPages() {
    verifiedRequest++
    verifiedOwner=null
    verifiedGroup?.remove()
    verifiedGroup=null
    el('verified-pages').hidden=true
  }
  function setupVerifiedPages(owner, force=false) {
    resetVerifiedPages()
    const total=snapshot.deferredVerified?.[owner]||0
    if(!total&&!force)return
    verifiedOwner=owner
    el('verified-pages').hidden=false
    const prev=el('verified-prev'), next=el('verified-next'), count=el('verified-count')
    let offset=0
    async function load(start) {
      const ticket=++verifiedRequest
      prev.disabled=next.disabled=true
      count.textContent='取得中…'
      try {
        const response=await fetch('/api/browse/'+snapshotId+'/verified-traces/'+owner+'?start='+start)
        if(!response.ok)throw Error('検証Traceを取得できません。')
        const page=await response.json()
        if(ticket!==verifiedRequest||!dialog.open)return
        verifiedGroup?.remove()
        verifiedGroup=document.createElement('optgroup')
        verifiedGroup.label='検証Trace'
        for(const trace of page.items){
          if(!db.has(trace.id))db.set(trace.id,{...trace,anchors:[]})
          verifiedGroup.append(new Option(states[trace.reviewState]+' · '+trace.id+' → '+endpoint(trace.to),trace.id))
        }
        target.append(verifiedGroup)
        offset=start
        count.textContent=page.total ? (start+1)+'–'+(start+page.items.length)+' / '+page.total : '0 件'
        next.textContent='次の検証Trace'
        prev.disabled=start===0
        next.disabled=start+20>=page.total
        if(page.items.length){target.value=page.items[0].id;reason.value='';inspect()}
      } catch(error) {
        if(ticket===verifiedRequest){count.textContent=error.message;next.disabled=false}
      }
    }
    count.textContent=total+' 件'
    prev.disabled=true
    next.disabled=false
    prev.onclick=()=>load(Math.max(0,offset-20))
    next.onclick=()=>load(offset===0&&!verifiedGroup?0:offset+20)
    next.textContent='検証Traceを取得'
  }
  const queue = []
  const holds=createReviewHolds({
    getItem:key=>sessionStorage.getItem(key),setItem:(key,value)=>sessionStorage.setItem(key,value),
    get length(){return sessionStorage.length},key:i=>sessionStorage.key(i),
    removeItem:key=>sessionStorage.removeItem(key)
  },snapshot)
  const held=new Map(holds.list().map(([id,entry])=>[id,{label:id,...entry,snapshotId}]))
  window.addEventListener('sael:permission-revoked',()=>{holds.revoke();held.clear()},{once:true})
  function syncQueueSelection(){
    for(const button of el('global-items').querySelectorAll('[data-trace-id]')){
      if(button.dataset.traceId===target.value&&!proposalMode)button.setAttribute('aria-current','true')
      else button.removeAttribute('aria-current')
    }
  }
  // Search remains editable; arrow keys move through the visible review queue.
  // Moving focus never selects a trace or records a decision.
  bindResultListNavigation(el('global-query'),el('global-items'),{
    enabled:()=>dialog.open&&!el('global-list').hidden&&!writing&&!frozen
  })
  let globalTicket=0, globalTimer, globalOffset=0
  let selectionTicket=0, selectionController=null
  const selectTrace=async(id,label,sourceId=null,kind='Trace')=>{
    const ticket=++selectionTicket
    selectionController?.abort()
    selectionController=new AbortController()
    try{if(sourceId)await navigateRequirement(sourceId,selectionController.signal)}
    catch(error){if(ticket===selectionTicket&&error.name!=='AbortError')status.textContent=error.message;return}
    if(ticket!==selectionTicket||!dialog.open)return
    if(!db.has(id))db.set(id,{id,kind})
    if(!Array.from(target.options).some(option=>option.value===id))target.add(new Option(label,id))
    target.value=id
    reason.value=''
    proposalMode=false
    revisionSourceStale=false
    fields.hidden=true
    target.hidden=false
    el('approve').hidden=el('reject').hidden=false
    el('save').hidden=el('queue').hidden=true
    inspect()
    return true
  }
  async function loadGlobal(start=0){
    const ticket=++globalTicket, query=el('global-query').value.trim().slice(0,128)
    const state=el('global-state').value, list=el('global-items')
    el('global-count').textContent='候補を取得中…'
    try{
      let page
      const kind=el('global-kind').value
      if(kind!=='Trace'){
        const params=new URLSearchParams({q:query,state,kind,start:String(start),size:'20'})
        const response=await fetch('/api/browse/'+snapshotId+'/review-targets?'+params,{signal:readController.signal})
        if(!response.ok)throw Error('レビュー対象を取得できません。版を確認してください。')
        page=await response.json()
      }else if(snapshot.windowed){
        const params=new URLSearchParams({q:query,state,start:String(start),size:'20'})
        const response=await fetch('/api/browse/'+snapshotId+'/review-traces?'+params,{signal:readController.signal})
        if(ticket!==globalTicket)return
        if([401,403,409].includes(response.status)){
          list.replaceChildren()
          throw Error('認可または版が変わりました。最新版を読み込んでください。')
        }
        if(!response.ok)throw Error('候補を取得できません。')
        page=await response.json()
      } else {
        const matches=records.filter(row=>row.kind==='Trace'&&(state==='all'||row.reviewState===state)&&
          (!query||[row.id,row.from.id,row.to.id,row.relation,row.owner,row.rationale].join(' ').toLowerCase().includes(query.toLowerCase())))
          .sort((a,b)=>a.id.localeCompare(b.id))
        page={total:matches.length,items:matches.slice(start,start+20)}
      }
      if(ticket!==globalTicket)return
      globalOffset=start
      // Reuse rows by stable ID so a refresh does not displace keyboard focus
      // or reset the queue's scroll position.
      const old=new Map([...list.querySelectorAll('button[data-trace-id]')].map(b=>[b.dataset.traceId,b]))
      const focused=list.contains(document.activeElement)?document.activeElement:null
      const scroll=list.scrollTop
      let cursor=list.firstElementChild
      for(const row of page.items){
        const button=old.get(row.id)||document.createElement('button')
        old.delete(row.id)
        button.dataset.traceId=row.id
        button.dataset.sourceId=row.from?.id||''
        button.dataset.kind=row.kind||'Trace'
        const caption=[row.id,states[row.reviewState]||row.reviewState,row.from?row.from.id+' → '+row.to.id:row.title,row.relation||row.kind,
          row.owner||'担当未設定','v'+row.revision,row.rationale||''].join(' · ')
        if(button.textContent!==caption)button.textContent=caption
        button.onclick=()=>selectTrace(row.id,row.from?row.id+' → '+endpoint(row.to):row.id+' · '+row.title,row.from?.id||null,row.kind||'Trace')
        if(button!==cursor)list.insertBefore(button,cursor)
        cursor=button.nextElementSibling
      }
      for(const button of old.values())button.remove()
      syncQueueSelection()
      if(focused&&focused!==list&&!list.contains(focused))list.focus({preventScroll:true})
      else if(focused&&document.activeElement!==focused)focused.focus({preventScroll:true})
      list.scrollTop=scroll
      el('global-count').textContent=page.total ? (start+1)+'–'+(start+page.items.length)+' / '+page.total : '0 件'
      el('global-prev').disabled=start===0
      el('global-next').disabled=start+20>=page.total
    }catch(error){if(ticket===globalTicket)el('global-count').textContent=error.message}
  }
  el('global').onclick=()=>{
    const section=el('global-list')
    section.hidden=!section.hidden
    if(!section.hidden)loadGlobal()
  }
  el('global-query').oninput=()=>{globalTicket++;clearTimeout(globalTimer);globalTimer=setTimeout(()=>loadGlobal(),250)}
  el('global-state').onchange=()=>loadGlobal()
  el('global-refresh').onclick=()=>loadGlobal(globalOffset)
  el('global-kind').onchange=()=>loadGlobal(0)
  el('global-prev').onclick=()=>loadGlobal(Math.max(0,globalOffset-20))
  el('global-next').onclick=()=>loadGlobal(globalOffset+20)
  const filterTarget=()=>{
    const query=el('filter').value.trim().toLowerCase()
    for(const option of target.options)option.hidden=!!query&&!option.textContent.toLowerCase().includes(query)
  }
  el('filter').oninput=filterTarget
  el('hold').onclick=()=>{
    if(!target.value||!pending||proposal()||!reason.value.trim()||writing||frozen){
      if(!reason.value.trim())status.textContent='理由欄に保留理由を入力してください。'
      return
    }
    const saved=holds.put(target.value,reason.value.trim(),pending.kind)
    if(!saved.accepted){status.textContent='保留できません。件数または理由の長さを確認してください。';return}
    held.set(target.value,{label:target.selectedOptions[0]?.textContent||target.value,
      reason:reason.value.trim(),kind:pending.kind,snapshotId})
    confirm.checked=false;update()
    status.textContent=saved.persisted?'このタブの同じ版で保留を保持します。':'保存領域を利用できないため、この画面内だけで保持します。'
  }
  el('held').onclick=()=>{
    const list=el('held-list')
    list.hidden=!list.hidden
    list.replaceChildren()
    for(const [id,entry] of held){
      const row=add(list,'p',entry.label+' · '+entry.reason+' · '+entry.snapshotId.slice(0,12)+' ')
      add(row,'button','確認').onclick=async()=>{
        if(!await selectTrace(id,entry.label,null,entry.kind))return
        reason.value=entry.reason
        confirm.checked=false;update()
      }
      add(row,'button','保留解除').onclick=()=>{held.delete(id);holds.remove(id);list.hidden=true}
    }
    if(!held.size)add(list,'small','保留はありません。')
  }
  function renderQueue() {
    el('batch').hidden = !queue.length
    el('batch-export-text').hidden=true
    el('batch-export-text').value=''
    const list = el('batch-list')
    list.replaceChildren()
    queue.forEach((record, index) => {
      const row = add(list, 'p', record.title + ' · ' + record.rationale + ' ')
      const remove = add(row, 'button', '除外')
      remove.onclick = () => { queue.splice(index, 1); renderQueue(); update() }
      const detail = document.createElement('details')
      add(detail, 'summary', '関連先と範囲を確認')
      add(detail, 'pre', JSON.stringify(record, null, 2))
      list.append(detail)
    })
    el('batch-confirm').checked = false
  }
  const proposal = () => proposalMode
  el('version').textContent = profileId + ' · ' + snapshotId.slice(0,12)
  el('version').title = snapshotId
  el('close').onclick = () => dialog.close()
  dialog.oncancel = e => { if (writing) e.preventDefault() }
  dialog.addEventListener('close',()=>{
    selectionTicket++;selectionController?.abort();readController.abort()
    anchorTicket++;anchorRequest?.abort();clearTimeout(anchorSearchTimer);anchorLoading=false
  })
  el('global-items').addEventListener('keydown',e=>{
    if(e.altKey||e.ctrlKey||e.metaKey||e.shiftKey||e.isComposing||e.keyCode===229)return
    if(!['ArrowDown','ArrowUp','Home','End'].includes(e.key))return
    const rows=[...el('global-items').querySelectorAll('button[data-trace-id]')]
    const i=rows.indexOf(document.activeElement)
    if(i<0)return
    const next=e.key==='Home'?0:e.key==='End'?rows.length-1:Math.max(0,Math.min(rows.length-1,i+(e.key==='ArrowDown'?1:-1)))
    e.preventDefault();rows[next].focus()
  })
  dialog.addEventListener('keydown',e=>{
    if(e.key==='Escape'&&!writing){e.preventDefault();dialog.close()}
  })
  el('reload').onclick = () => location.reload()

  let savingAction=null
  function update() {
    if(savingAction&&(!(writing||frozen)||document.activeElement!==savingAction)){
      savingAction.removeAttribute('aria-disabled')
      savingAction=null
    }
    const disable=(button,disabled)=>{
      const keep=button===savingAction&&(writing||frozen)&&document.activeElement===button
      button.disabled=keep?false:disabled
      if(keep)button.setAttribute('aria-disabled','true')
    }
    const ready = !writing && !frozen && !revisionSourceStale && pending && reason.value.trim() && confirm.checked
    el('group-add').disabled=!ready||!pending?.canApprove||!!proposal()||group.size>=100
    el('group-save').disabled=writing||frozen||!group.size||!groupPreview||!el('group-confirm').checked||!confirmedGroupIds(groupRequest().reviews.map(r=>({id:r.targetId})),confirmedTargets)||groupRequest().reviews.some(m=>!m.reason.trim())
    el('approve-next').hidden=el('approve').hidden||!nextReviewTarget()
    disable(el('approve-next'),!ready||!pending?.canApprove||!nextReviewTarget())
    disable(el('approve'),!ready || !pending.canApprove)
    disable(el('reject'),!ready)
    disable(el('save'),!ready||!!queue.length)
    el('queue').disabled = !ready || queue.length >= 100
    disable(el('batch-save'),writing || frozen || !queue.length || !el('batch-confirm').checked)
    confirm.disabled = !pending || !reason.value.trim() || writing || frozen
    // Disabling the focused native button drops keyboard focus in browsers.
    // Keep that action focusable while the write is pending or finalized.
    if(savingAction){
      if((writing||frozen)&&document.activeElement===savingAction){
        savingAction.disabled=false
        savingAction.setAttribute('aria-disabled','true')
      }else{
        savingAction.removeAttribute('aria-disabled')
        savingAction=null
      }
    }
  }

  function reset() {
    generation++
    readController.abort()
    readController=new AbortController()
    extract=createRangeReader(readController.signal)
    pending = null
    confirm.checked = false
    history.replaceChildren()
    history.open = false
    history.hidden = true
    preview.replaceChildren()
    status.textContent = ''
    relocationTrace=null
    relocationTicket++
    relocationChoices.clear()
    update()
  }

  async function beginRangeRevision(trace, selectedSpans=null, sourceStale=false){
    mode(true)
    revisionOf=trace.id
    revisionBase=structuredClone(trace)
    relation.value=trace.relation
    destinations()
    if(!Array.from(from.options).some(option=>option.value===endpoint(trace.from)))
      from.add(new Option(endpoint(trace.from),endpoint(trace.from)))
    from.value=endpoint(trace.from)
    await fillDestinations(trace.to.id)
    if(!proposal()||revisionOf!==trace.id||!dialog.open)return
    el('role').value=trace.role
    if(selectedSpans){
      spans.value=selectedSpans.map(item=>item.position).join('\n')
      syncRanges()
      const roles=new Map(selectedSpans.map(item=>['span:'+item.position,item.role]))
      for(const item of rangeDrafts)item.role=roles.get(item.key)||null
      showRangeOrder()
    }
    revisionSourceStale=sourceStale
    update()
    status.textContent='修正元 '+trace.id+'。範囲と理由を確認し、新しい候補として保存してください。'
    if(sourceStale)status.textContent='修正元 '+trace.id+
      '。保存前に登録 Artifact の contentHash を現行原文へ更新し、最新版を読み込んでください。'
  }

  function showHistory(trace) {
    history.hidden = false
    const seen = new Set()
    let id = trace.previousReviewId
    const title = add(history, 'summary', '')
    while (id && db.has(id) && !seen.has(id)) {
      seen.add(id)
      const item = db.get(id)
      add(history, 'p', [states[item.decision], item.reviewer, item.reviewedAt, item.reason,
        item.id, item.targetDigest.slice(0,12)].join(' · '))
      const audit=item.extensions?.sampleAudit
      if(audit){const details=add(history,'details','');add(details,'summary','抜取監査の記録')
        add(details,'p','seed '+audit.seed+' · 抽出 '+audit.size+' / 母集団 '+audit.population.length)
        for(const p of audit.population)add(details,'p',p.id+' · '+p.digest)}
      id = item.previousReviewId
    }
    title.textContent = 'レビュー履歴　' + seen.size + ' 件'
  }

  function showReviewChanges(panel, trace) {
    if (!('reviewChanges' in trace)) return
    const details = add(panel, 'details', '')
    details.open = true
    add(details, 'summary', '直近のレビューからの変更')
    if (!trace.reviewChanges) {
      add(details, 'p', '旧レビューに比較用の記録がありません。履歴と現行の根拠を確認してください。')
      return
    }
    const labels = {fields:'関連付け', dependencies:'参照レコードのハッシュ', sources:'原文と範囲の解決状態'}
    let count = 0
    for (const [section, changes] of Object.entries(trace.reviewChanges)) {
      for (const [key, change] of Object.entries(changes)) {
        count++
        add(details, 'strong', labels[section] + ' · ' + key)
        add(details, 'pre', 'レビュー時\n' + JSON.stringify(change.previous, null, 2) +
          '\n現在\n' + JSON.stringify(change.current, null, 2))
        if(section==='sources'&&change.current?.resolved&&change.current?.artifactId&&change.current?.hash){
          const button=add(details,'button','現行版の原文範囲を確認')
          button.type='button'
          const message=add(details,'small','')
          button.onclick=async()=>{
            const ticket=generation, signal=readController.signal
            button.disabled=true
            try{
              let anchor=db.get(key)
              if(!anchor&&snapshot.lazyAnchors){
                const res=await fetch('/api/browse/'+snapshotId+'/anchor/'+key,{signal})
                if(!res.ok)throw Error('原文範囲を取得できません。')
                anchor=await res.json()
              }
              if(ticket!==generation||signal.aborted)return
              const file=db.get(change.current.artifactId)
              const destination=reviewSourceDestination(change.current,anchor,file)
              if(!destination)
                throw Error('現行版の範囲を確認できません。最新版を読み込んでください。')
              window.dispatchEvent(new CustomEvent('sael:source-jump',{
                detail:destination
              }))
            }catch(error){if(!signal.aborted)message.textContent=error.message}
            finally{button.disabled=false}
          }
        }else if(section==='sources')add(details,'small','現行の解決済み範囲がないため直接移動できません。')
      }
    }
    if (!count) add(details, 'p', '記録された項目に差分はありません。プロファイルと範囲を確認してください。')
    if(trace.reviewState==='stale')add(details,'p','現行の仕様根拠を確認し、必要な範囲を更新してから再レビューしてください。承認可否は保存時にも確認されます。')
  }

  async function loadTracePreview(id,offset=0) {
    const response=await fetch('/api/browse/'+snapshotId+'/trace-preview/'+id+'?start='+offset,
      {signal:readController.signal})
    if(!response.ok)throw Error('レビュー対象を取得できません。版を再確認してください。')
    return response.json()
  }

  async function show(trace, ticket, offset=0, previewPage=null) {
    const reader=extract, signal=readController.signal
    const panel = document.createDocumentFragment()
    const left = db.get(trace.from.id)
    let right = db.get(trace.to.id)
    if(snapshot.windowed&&right?.kind==='VerificationPattern'&&!right.expected){
      const res=await fetch('/api/browse/'+snapshotId+'/pattern/'+right.id)
      if(!res.ok)throw Error('版を再確認してください。')
      right=await res.json()
      if(ticket!==generation)return
      db.set(right.id,right)
    }
    const field = left?.expected?.find(cp => cp.id === trace.from.fieldId) ||
      left?.acceptance?.find(item => item.id === trace.extensions?.acceptanceId)
    add(panel, 'strong', endpoint(trace.from) + ' → ' + trace.relation + ' → ' + endpoint(trace.to))
    add(panel, 'p', [trace.role, trace.origin, trace.rationale].filter(Boolean).join(' · '))
    add(panel, 'p', field?.expected || left?.statement || left?.title || '起点が見つかりません')
    if (right?.kind === 'VerificationPattern') {
      add(panel, 'p', right.title + '　' + right.stimulus.map(s => s.action).join(' / '))
      for (const cp of right.expected) add(panel, 'div', cp.id + '　' + cp.expected)
      if(snapshot.windowed && trace.relation==='verified_by' && !proposal()){
        add(panel,'button','パタンの観測・刺激Traceを参照').onclick=()=>{
          if(!Array.from(target.children).some(option=>option.tagName==='OPTION'&&option.value===trace.id))
            target.append(new Option(trace.id+' → '+endpoint(trace.to),trace.id))
          setupVerifiedPages(trace.to.id,true)
          el('verified-next').click()
        }
      }
    }
    const local = new Map((proposal() ? trace.extensions?.newAnchors || [] : []).map(a => [a.id,a]))
    const anchorRoles=new Map((trace.anchors||[]).map(ref=>[ref.anchorId,ref.role]))
    const refs = previewPage ? previewPage.ids : [...(left?.sourceAnchors || []), ...[...trace.anchors].sort((a,b) => a.order-b.order).map(a => a.anchorId)]
    const total = previewPage ? previewPage.total : refs.length
    const anchorRequests=new Map()
    const previews=await mapConcurrent(previewPage ? refs : refs.slice(offset,offset+20),4,async id=>{
      if(signal.aborted)throw new DOMException('Aborted','AbortError')
      let anchor=local.get(id)||db.get(id)
      if(!anchor&&snapshot.lazyAnchors){
        if(!anchorRequests.has(id))anchorRequests.set(id,(async()=>{
          const response=await fetch('/api/browse/'+snapshotId+'/anchor/'+id,{signal})
          if(!response.ok)return null
          const item=await response.json()
          if(!signal.aborted)db.set(id,item)
          return item
        })())
        anchor=await anchorRequests.get(id)
      }
      if(!anchor)return {id}
      if(anchor.valid===false)return {id,anchor}
      const file=db.get(anchor.artifact)
      if(!file)return {id}
      const preview=await readRangePreview(reader,file,anchor.snapshot.span,page,signal)
      return {id,anchor,file,...preview}
    })
    if(relocationTrace!==trace.id){
      relocationTrace=trace.id
      relocationChoices.clear()
    }
    async function useRelocation(id,span,sourceStale){
      const selection=++relocationTicket
      relocationChoices.set(id,span)
      const links=trace.anchors||[]
      try{
        const ranges=await mapConcurrent([...links].sort((a,b)=>a.order-b.order),4,async ref=>{
          if(relocationChoices.has(ref.anchorId))return {span:relocationChoices.get(ref.anchorId),role:ref.role}
          let anchor=db.get(ref.anchorId)
          if(!anchor&&snapshot.lazyAnchors){
            const response=await fetch('/api/browse/'+snapshotId+'/anchor/'+ref.anchorId,{signal})
            if(response.ok){anchor=await response.json();db.set(ref.anchorId,anchor)}
          }
          return anchor?.valid?{span:anchor.snapshot.span,role:ref.role}:null
        })
        if(signal.aborted||ticket!==generation||selection!==relocationTicket)return
        if(ranges.some(item=>!item)){
          status.textContent='未解決の範囲それぞれで候補を選択してください。'
          return
        }
        const positions=ranges.map(({span:s,role})=>({
          position:s.startLine+':'+s.startColumn+'-'+s.endLine+':'+s.endColumn,role
        }))
        if(new Set(positions.map(p=>p.position)).size!==positions.length){
          status.textContent='複数の範囲が重複しています。候補を再確認してください。';return
        }
        await beginRangeRevision(trace,positions,sourceStale)
      }catch(error){if(!signal.aborted&&ticket===generation)status.textContent=error.message}
    }
    const relocationGroups=new Map()
    for(const {id,anchor} of previews){
      if(anchor?.valid!==false||anchor.locator?.type!=='range')continue
      const key=anchor.artifact+'|'+anchor.snapshot.contentHash
      if(!relocationGroups.has(key))relocationGroups.set(key,[])
      relocationGroups.get(key).push({id,anchor})
    }
    for(const group of relocationGroups.values()){
      if(group.length<2||group.length>100)continue
      const search=add(panel,'button','旧原文から一括探索 · '+group.length+'範囲')
      const results=add(panel,'div','')
      search.onclick=async()=>{
        search.disabled=true;results.textContent='探索中…'
        try{
          const artifact=group[0].anchor.artifact
          const query=new URLSearchParams({ids:group.map(item=>item.id).join(',')})
          const response=await fetch('/api/browse/'+snapshotId+'/relocate-anchors/'+artifact+'?'+query,{signal})
          if(!response.ok)throw Error(response.status===404?'旧原文が保持されていません。':
            response.status===503?'探索中です。後で再試行してください。':'版を再確認してください。')
          const data=await response.json()
          if(signal.aborted||ticket!==generation)return
          results.replaceChildren()
          add(results,'small','文字列一致の候補 · コメント内を含みます。承認状態は変わりません。')
          for(const {id} of group){
            const match=data.anchors[id]
            const row=add(results,'div',id+' · '+match.status+(match.truncated?' · 一部省略':''))
            for(const span of match.candidates){
              const jump=add(row,'button',span.startLine+':'+span.startColumn+'–'+span.endLine+':'+span.endColumn)
              jump.onclick=()=>window.dispatchEvent(new CustomEvent('sael:source-jump',{
                detail:{artifact,span,search:true,relatedIds:[trace.from.id]}
              }))
              if(trace.relation==='implemented_by'&&trace.to.id===artifact&&!trace.deferredAnchorCount&&
                  trace.anchors?.length<=100&&trace.anchors.some(ref=>ref.anchorId===id)){
                const use=add(row,'button','修正案に使用')
                use.onclick=()=>useRelocation(id,span,data.sourceStale)
              }
            }
          }
        }catch(error){if(!signal.aborted)results.textContent=error.message}
        finally{search.disabled=false}
      }
    }
    for (const {id,anchor,file,text,truncated} of previews) {
      if (ticket !== generation) return
      if (!anchor) {
        add(panel, 'p', id + '　未解決')
        continue
      }
      if(anchor.valid===false){
        add(panel,'p',id+' · 未解決 · '+anchor.artifact)
        if(anchor.locator?.type==='range'){
          const search=add(panel,'button','旧原文から一致範囲を探索')
          const results=add(panel,'div','')
          search.onclick=async()=>{
            search.disabled=true;results.textContent='探索中…'
            try{
              const response=await fetch('/api/browse/'+snapshotId+'/relocate-anchor/'+id,{signal})
              if(!response.ok)throw Error(response.status===404?
                '旧原文が保持されていません。旧版を用意して CLI の relocate-anchor を使用してください。':
                response.status===503?'探索中です。後で再試行してください。':'版を再確認してください。')
              const data=await response.json()
              if(signal.aborted)return
              results.replaceChildren()
              add(results,'small','文字列一致の候補 · '+data.status+(data.truncated?' · 一部省略':'')+
                ' · コメント内の一致を含みます。承認状態は変わりません。')
              if(data.sourceStale){
                const box=add(results,'div','')
                add(box,'p','原文の登録版が古いため、関連付けの保存前に Artifact の更新が必要です。')
                const label=add(box,'label','更新理由 ')
                const why=add(label,'input','')
                why.maxLength=1000
                const preview=add(box,'button','登録更新をプレビュー')
                const detail=add(box,'div','')
                const request=async body=>{
                  const res=await fetch('/api/v1/artifact-refresh',{method:'POST',headers:{
                    'Content-Type':'application/json','X-SAEL-Session':session,'X-SAEL-Confirm':'yes'},
                    body:JSON.stringify(body)})
                  const result=await res.json()
                  if(!res.ok)throw Error(result.message||'更新できません。最新版を確認してください。')
                  return result.data
                }
                preview.onclick=async()=>{
                  if(!why.value.trim()){detail.textContent='更新理由を入力してください。';return}
                  preview.disabled=true
                  const body={snapshotId,artifactId:anchor.artifact,reason:why.value.trim()}
                  try{
                    const plan=await request(body)
                    if(signal.aborted)return
                    detail.replaceChildren()
                    add(detail,'p',plan.sidecar+' · rev '+plan.oldRevision+' → '+plan.newRevision)
                    add(detail,'small',plan.oldHash+' → '+plan.newHash)
                    const checkLabel=add(detail,'label',' 登録情報の更新と画面の再読み込みを確認 ')
                    const check=add(checkLabel,'input','');check.type='checkbox'
                    const apply=add(detail,'button','登録を更新して再読み込み')
                    apply.disabled=true
                    check.onchange=()=>{apply.disabled=!check.checked}
                    why.oninput=()=>{detail.replaceChildren();preview.disabled=false}
                    apply.onclick=async()=>{
                      if(!check.checked)return
                      apply.disabled=true
                      try{await request({...body,planDigest:plan.planDigest});location.reload()}
                      catch(error){detail.textContent=error.message;preview.disabled=false}
                    }
                  }catch(error){detail.textContent=error.message;preview.disabled=false}
                }
              }
              for(const span of data.candidates){
                const jump=add(results,'button','候補 '+span.startLine+':'+span.startColumn+'–'+span.endLine+':'+span.endColumn)
                jump.onclick=()=>window.dispatchEvent(new CustomEvent('sael:source-jump',{
                  detail:{artifact:anchor.artifact,span,search:true,relatedIds:[trace.from.id]}
                }))
                if(trace.relation==='implemented_by'&&trace.to.id===anchor.artifact&&
                    !trace.deferredAnchorCount&&trace.anchors?.length<=100&&
                    trace.anchors.some(ref=>ref.anchorId===id)){
                  const use=add(results,'button','この範囲を修正案に使用')
                  use.onclick=()=>useRelocation(id,span,data.sourceStale)
                }
              }
            }catch(error){if(!signal.aborted)results.textContent=error.message}
            finally{search.disabled=false}
          }
        }
        continue
      }
      const span = anchor.snapshot.span
      const position = span.startLine + ':' + span.startColumn + '–' + span.endLine + ':' + span.endColumn
      add(panel, 'small', (local.has(id) ? '新規 ' : '既存 ') + id + ' · ' + file.path + ' · ' +
        position + ' · ' + file.hash.slice(0,12) + (anchorRoles.get(id)?' · '+anchorRoles.get(id):''))
      const jump=add(panel,'button','比較ビューで全範囲を表示')
      jump.type='button'
      jump.onclick=()=>window.dispatchEvent(new CustomEvent('sael:source-jump',{
        detail:{artifact:anchor.artifact,span,search:true,relatedIds:[trace.from.id]}
      }))
      if(text!==null)add(panel, 'pre', text)
      if(truncated)add(panel,'p',text===null?'原文をプレビューできません。比較ビューで範囲を確認してください。':
        '長い範囲の先頭のみ表示しています。全範囲は比較ビューで確認してください。')
      if(!local.has(id)){
        const details=add(panel,'details','')
        add(details,'summary','共有リンクへの影響を確認')
        const list=add(details,'div','')
        let loaded=false
        const load=async start=>{
          list.replaceChildren()
          add(list,'small','取得中…')
          try {
            let page
            if(snapshot.windowed){
              const response=await fetch('/api/browse/'+snapshotId+'/anchor-traces/'+id+'?start='+start,{signal:readController.signal})
              if(!response.ok)throw Error('共有リンクを取得できません。')
              page=await response.json()
            } else {
              const links=records.filter(row=>row.kind==='Trace'&&row.anchors.some(ref=>ref.anchorId===id))
                .sort((a,b)=>a.id.localeCompare(b.id))
              page={total:links.length,items:links.slice(start,start+20)}
            }
            if(ticket!==generation)return
            list.replaceChildren()
            add(list,'small','共有Trace '+page.total+' 件（却下・要再確認を含む）')
            for(const item of page.items){
              const button=add(list,'button',item.id+' · '+item.from.id+' → '+endpoint(item.to)+' · '+states[item.reviewState])
              button.onclick=()=>selectTrace(item.id,item.id+' → '+endpoint(item.to),item.from.id)
            }
            if(start>0)add(list,'button','前へ').onclick=()=>load(Math.max(0,start-20))
            if(start+20<page.total)add(list,'button','次へ').onclick=()=>load(start+20)
          } catch(error){
            if(ticket===generation){list.replaceChildren();add(list,'small',error.message)}
          }
        }
        details.ontoggle=()=>{if(details.open&&!loaded){loaded=true;load(0)}}
      }
    }
    if (refs.length) add(panel, 'small', '行・列で指定した弱いアンカーです。構文上の対応を確認してください。')
    if (total>20) {
      add(panel,'p',(offset+1)+'–'+Math.min(offset+20,total)+' / '+total+' 範囲')
      const navigate=async next=>{
        reset()
        const nextTicket=generation
        try {
          const result=previewPage ? await loadTracePreview(trace.id,next) : null
          if(nextTicket===generation)await show(result?.trace||trace,nextTicket,next,result?.preview||null)
        } catch(error) {
          if(nextTicket===generation)status.textContent=error.message
        }
      }
      if(offset>0)add(panel,'button','前の範囲').onclick=()=>navigate(Math.max(0,offset-20))
      if(offset+20<total)add(panel,'button','次の範囲').onclick=()=>navigate(offset+20)
    }
    if (ticket !== generation) return
    if (proposal()) {
      if(revisionSourceStale)add(panel,'p','保存には登録 Artifact の contentHash 更新と最新版の読み込みが必要です。')
      if(revisionBase&&revisionOf===revisionBase.id){
        const comparison=add(panel,'section','')
        comparison.dataset.candidateDiff=''
        add(comparison,'strong','修正元と候補の差分 · '+revisionOf)
        const changes=traceCandidateDiff(revisionBase,trace)
        if(!changes.length)add(comparison,'p','関連付けフィールドの変更はありません。')
        for(const change of changes){
          add(comparison,'strong',change.field)
          add(comparison,'pre','修正元\n'+JSON.stringify(change.old,null,2)+'\n候補\n'+JSON.stringify(change.new,null,2))
        }
        add(comparison,'small','保存すると新しい候補を作成します。元リンクの承認状態は変更しません。')
      }
      const matches = (snapshot.grouped.get(trace.from.id)||[]).filter(t => endpoint(t.from) === endpoint(trace.from) &&
        t.relation === trace.relation && endpoint(t.to) === endpoint(trace.to))
      if (matches.length) add(panel, 'p', '同じ起点・関連先のリンク　' + matches.map(t => t.id).join('、'))
      add(panel, 'p', '追加予定　' + trace.id + ' · 新規アンカー ' + local.size + ' 件')
    } else {
      add(panel, 'small', states[trace.reviewState] + ' · ' + trace.targetDigest.slice(0,12))
      if(trace.reviewReason) add(panel,'p','直近の判断理由 · '+trace.reviewReason)
      showReviewChanges(panel, trace)
      if(trace.reproposalOrigin) add(panel,'p','再提案元 · '+trace.reproposalOrigin.targetId+
        ' · '+trace.reproposalOrigin.id+' · 却下理由 '+trace.reproposalOrigin.reason)
      if(trace.reproposalBasis){
        const changes = trace.reproposalBasis.changes
        const keys = changes ? Object.entries(changes).flatMap(([s,c]) => Object.keys(c).map(k => s+'.'+k)) : null
        add(panel,'p', '変更根拠 · ' + (keys === null ? '旧版の項目を比較できません' : keys.length ? keys.join('、') : '差分なし'))
      }
      if(trace.kind==='Trace'){
        add(panel,'button','Git 版と関連付けを比較').onclick=()=>
          document.dispatchEvent(new CustomEvent('sael:trace-diff',{detail:trace.id}))
      }
      if (!trace.canApprove) add(panel, 'p', 'このリンクは承認できません。範囲や履歴を確認してください。')
      if(trace.relation==='implemented_by'){
        add(panel,'button','範囲修正案を作成').onclick=()=>beginRangeRevision(trace)
      }
      showHistory(trace)
    }
    preview.replaceChildren(panel)
    pending = trace
    update()
  }

  function showPatternRecord(record, ticket) {
    const panel=document.createDocumentFragment()
    add(panel,'strong',record.title+' · 検証パタン')
    add(panel,'p',[record.reviewState||'proposed',record.lifecycle,
      record.extensions?.aiProposal?'AI候補':''].filter(Boolean).join(' · '))
    add(panel,'p',record.description||'説明なし')
    for(const id of record.requirements||[]){
      const requirement=db.get(id)
      add(panel,'p',(requirement?.id||id)+' · '+(requirement?.statement||requirement?.title||'要求文を取得できません'))
    }
    add(panel,'p','方式 '+record.method+' · 観点 '+record.viewpoints.join(', '))
    for(const item of record.preconditions)add(panel,'p','前提 '+item.text)
    for(const item of record.stimulus)add(panel,'p','刺激 '+item.event+' × '+item.repeat+' · '+item.action)
    for(const item of record.expected){
      add(panel,'p',item.id+' · '+item.timing+' · '+item.expected)
      add(panel,'small','観測 '+item.observables.join(', ')+' · 義務 '+item.obligationRefs.join(', '))
    }
    showReviewChanges(panel,record)
    if(ticket!==generation)return
    if(!record.canApprove)add(panel,'p','このパタンは承認できません。参照先と版を確認してください。')
    showHistory(record)
    preview.replaceChildren(panel)
    pending=record
    update()
  }

  function showSourceRecord(record,ticket){
    const panel=document.createDocumentFragment()
    add(panel,'strong',record.id+' · '+record.title+' · '+record.kind)
    add(panel,'p',(states[record.reviewState]||record.reviewState)+' · v'+record.revision+' · '+record.targetDigest.slice(0,12))
    for(const key of ['statement','condition','applicability','reason','rationale','impact','mitigation','expiresAt'])
      if(record[key])add(panel,'p',key+' · '+record[key])
    if(record.reviewReason)add(panel,'p','直近の判断理由 · '+record.reviewReason)
    if(record.requirementId){
      const button=add(panel,'button',record.requirementId+' · 要求をレビュー')
      button.onclick=()=>selectTrace(record.requirementId,record.requirementId,null,'Requirement')
    }
    for(const id of record.sourceAnchors||[]){
      const button=add(panel,'button',id+' · 現行原文を確認')
      const message=add(panel,'small','')
      button.onclick=async()=>{
        const signal=readController.signal
        button.disabled=true
        try{
          let anchor=db.get(id)
          if(!anchor&&snapshot.lazyAnchors){
            const response=await fetch('/api/browse/'+snapshotId+'/anchor/'+id,{signal})
            if(response.ok)anchor=await response.json()
          }
          if(signal.aborted||ticket!==generation)return
          const file=db.get(anchor?.artifact)
          const destination=reviewSourceDestination({resolved:anchor?.valid===true,artifactId:anchor?.artifact,hash:file?.hash},anchor,file)
          if(!destination)throw Error('現行の原文範囲を確認できません。')
          window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:destination}))
        }catch(error){if(!signal.aborted)message.textContent=error.message}
        finally{button.disabled=false}
      }
    }
    showReviewChanges(panel,record)
    if(!record.canApprove)add(panel,'p','この対象は承認できません。参照先と版を確認してください。')
    if(ticket!==generation)return
    showHistory(record)
    preview.replaceChildren(panel);pending=record;update()
  }

  async function inspect() {
    syncQueueSelection()
    reset()
    const ticket = generation
    try {
      if (!proposal()) {
        if (!target.value) throw Error('この要求の関連付けはありません。')
        let item=db.get(target.value)
        if(['Requirement','VerificationObligation','Waiver'].includes(item?.kind)){
          const response=await fetch('/api/browse/'+snapshotId+'/review-target/'+item.id,{signal:readController.signal})
          if(!response.ok)throw Error('レビュー対象を取得できません。版を確認してください。')
          item=await response.json()
          if(ticket===generation)showSourceRecord(item,ticket)
          return
        }
        if(item?.kind==='Trace' && snapshot.windowed && !proposal()){
          const result=await loadTracePreview(item.id)
          if(ticket!==generation)return
          await show(result.trace,ticket,0,result.preview)
          return
        }
        if(item&&!item.targetDigest&&snapshot.windowed){
          const kind=item.kind==='VerificationPattern'?'pattern':'trace'
          const response=await fetch('/api/browse/'+snapshotId+'/'+kind+'/'+item.id,{signal:readController.signal})
          if(!response.ok)throw Error('レビュー対象を取得できません。')
          item=await response.json()
          if(ticket!==generation)return
        }
        if(item?.kind==='VerificationPattern')showPatternRecord(item,ticket)
        else await show(item, ticket)
        return
      }
      const role = el('role').value.trim(), destination = db.get(to.value)
      if (!role || !from.value || !destination) throw Error('起点・関連先・役割を指定してください。')
      const [id, fieldId] = from.value.split('/')
      let newAnchors = [], ordered=[]
      if (!el('ranges').hidden) {
        syncRanges()
        const entries=rangeDrafts.filter(item=>item.key.startsWith('span:')).map(item=>item.key.slice(5))
        newAnchors=await mapConcurrent(entries,4,entry=>makeAnchor(destination,entry,page,extract))
        if (generation !== ticket) return
        const generated=new Map(entries.map((entry,i)=>[entry,newAnchors[i].id]))
        ordered=rangeDrafts.map(item=>({anchorId:item.key.startsWith('anchor:')?item.key.slice(7):generated.get(item.key.slice(5)),
          role:(item.role??'').trim()||role}))
      }
      if (!el('ranges').hidden && !ordered.length) throw Error('既存または新規の範囲を指定してください。')
      const record = {schemaVersion:1, id:uid('TR'), title:from.value + ' → ' + to.value,
        kind:'Trace', lifecycle:'draft', revision:1, owner:'local', scope:[profileId], origin:'manual',
        from:fieldId ? {id,fieldId} : {id}, to:{id:to.value}, relation:relation.value, role,
        anchors:ordered.map((item,order) => ({...item,order}))}
      if (newAnchors.length) record.extensions = {newAnchors}
      await show(record, ticket)
    } catch (error) {
      if (ticket === generation) status.textContent = error.message
    }
  }

  let anchorIterator=null, anchorTicket=0, anchorLoading=false, anchorIds=new Set()
  let anchorRequest=null, anchorCursor=0, anchorSearchTimer=null
  async function appendAnchors() {
    if(anchorLoading||(!snapshot.windowed&&!anchorIterator))return
    const ticket=anchorTicket, iterator=anchorIterator
    anchorLoading=true;el('anchor-more').disabled=true
    let count=0, scanned=0
    try {
      if(snapshot.windowed){
        const signal=anchorRequest.signal
        do {
          const params=new URLSearchParams({q:el('anchor-search').value.trim(),start:anchorCursor})
          const response=await fetch('/api/browse/'+snapshotId+'/anchor-catalog/'+to.value+'?'+params,{signal})
          if(!response.ok)throw Error('範囲一覧を取得できません。')
          const page=await response.json()
          if(ticket!==anchorTicket)return
          for(const a of page.items){
            if(!db.has(a.id))db.set(a.id,a)
            if(!anchorIds.has(a.id)){anchors.add(new Option(a.label,a.id));anchorIds.add(a.id)}
          }
          anchorCursor=page.next
          count=page.items.length
        }while(anchorCursor!==null&&!count)
        el('anchor-more').hidden=anchorCursor===null
        return
      }
      while(count<100){
        const next=iterator.next()
        if(next.done){if(ticket===anchorTicket){anchorIterator=null;el('anchor-more').hidden=true}break}
        const a=next.value
        if(++scanned%1000===0){
          await new Promise(resolve=>setTimeout(resolve,0))
          if(ticket!==anchorTicket)return
        }
        if(!a.valid)continue
        const s=a.snapshot.span, label=a.id+' · L'+s.startLine+'–'+s.endLine
        if(!label.toLowerCase().includes(el('anchor-search').value.trim().toLowerCase()))continue
        if(anchorIds.has(a.id))continue
        anchors.add(new Option(label,a.id));anchorIds.add(a.id);count++
      }
    } catch(error) {
      if(ticket===anchorTicket&&error.name!=='AbortError')status.textContent=error.message
    } finally {
      if(ticket===anchorTicket){anchorLoading=false;el('anchor-more').disabled=false}
    }
  }
  function restartAnchors(preserve=false) {
    anchorTicket++;anchorLoading=false
    anchorRequest?.abort();anchorRequest=new AbortController();anchorCursor=0
    const selected=preserve?Array.from(anchors.selectedOptions,o=>new Option(o.text,o.value,true,true)):[]
    anchors.replaceChildren(...selected)
    anchorIds=new Set(selected.map(o=>o.value))
    anchorIterator=db.anchorsFor(to.value)[Symbol.iterator]()
    el('anchor-more').hidden=false
    return appendAnchors()
  }
  el('anchor-search').maxLength=100
  el('anchor-search').oninput=()=>{
    anchorTicket++;anchorRequest?.abort();anchorLoading=false
    clearTimeout(anchorSearchTimer)
    el('anchor-more').disabled=true
    anchorSearchTimer=setTimeout(()=>restartAnchors(true),180)
  }
  el('anchor-more').onclick=appendAnchors
  function ranges() {
    clearTimeout(anchorSearchTimer)
    anchors.replaceChildren()
    anchorTicket++;anchorIterator=null;anchorLoading=false
    anchorRequest?.abort()
    el('anchor-search').value=''
    spans.value = ''
    rangeDrafts=[];showRangeOrder()
    el('ranges').hidden = db.get(to.value)?.kind !== 'Artifact'
    if (el('ranges').hidden) return
    restartAnchors()
  }

  let availableKinds=[], searchTicket=0
  async function fillDestinations(preferred) {
    const ticket=++searchTicket
    const query=el('destination-search').value.trim().toLowerCase()
    to.replaceChildren()
    to.disabled=!!query
    const results=await db.searchDestinations(availableKinds,query,
      r=>r.lifecycle!=='deprecated' && r.profiles?.includes(profileId),()=>ticket===searchTicket)
    if(ticket!==searchTicket)return false
    for(const r of results){
      to.add(new Option(r.id+' · '+r.title,r.id))
    }
    if(ticket!==searchTicket)return false
    to.disabled=false
    const preferredRecord=typeof preferred==='string'?db.get(preferred):null
    if(preferredRecord&&availableKinds.includes(preferredRecord.artifactKind||preferredRecord.kind)&&
        preferredRecord.lifecycle!=='deprecated'&&preferredRecord.profiles?.includes(profileId)){
      if(!Array.from(to.options).some(option=>option.value===preferred)){
        const r=db.get(preferred)
        to.add(new Option(r.id+' · '+r.title,r.id))
      }
      to.value=preferred
    }
    ranges()
    return true
  }
  function destinations() {
    const rel = relation.value
    el('role').value = {implemented_by:'implementation', verified_by:'verification', observed_by:'check', realized_by:'stimulus'}[rel]
    from.replaceChildren()
    to.replaceChildren()
    if (rel === 'observed_by' || rel === 'realized_by') {
      for (const id of related) {
        for (const cp of db.get(id)?.[rel==='observed_by'?'expected':'stimulus'] || []) from.add(new Option(id + '/' + cp.id))
      }
    } else {
      from.add(new Option(current.id))
      if (rel === 'verified_by') for (const ac of current.acceptance) from.add(new Option(current.id + '/' + ac.id))
    }
    const kinds = {implemented_by:['rtl'], verified_by:['sva','VerificationPattern'],
      observed_by:['sva','checker','coverage','test','uvm'], realized_by:['test','uvm']}[rel]
    availableKinds=kinds
    el('destination-search').value=''
    fillDestinations()
  }

  function mode(newLink) {
    revisionSourceStale=false
    revisionOf=null
    revisionBase=null
    if(newLink)verifiedRequest++
    el('verified-pages').hidden=newLink||!verifiedOwner
    proposalMode = newLink
    fields.hidden = !newLink
    target.hidden = newLink
    el('new').hidden = false
    el('new').textContent = newLink ? 'レビューへ戻る' : '関連付けを提案'
    el('approve').hidden = el('reject').hidden = newLink
    el('save').hidden = !newLink
    el('queue').hidden = !newLink
    reason.value = ''
    if (newLink) {
      reset()
      destinations()
    } else inspect()
  }

  function lock(busy, finished) {
    if(busy){
      const focused=document.activeElement
      if([el('approve'),el('reject'),el('save'),el('batch-save')].includes(focused))savingAction=focused
    }
    writing = busy
    frozen = finished
    for (const input of dialog.querySelectorAll('button, input, select, textarea')) {
      if(input===savingAction&&document.activeElement===input)continue
      input.disabled = busy || finished
    }
    el('reload').hidden = !finished
    el('reload').disabled = el('close').disabled = busy
    update()
  }

  async function send(decision,advance=null) {
    if (writing || frozen || revisionSourceStale || !pending || !confirm.checked || !reason.value.trim()) return
    const draft = proposal(), body = {expectedSnapshotId:snapshotId, profileId}
    if (draft) body.record = {...pending, rationale:(revisionOf?'範囲修正案 '+revisionOf+' · ':'')+reason.value.trim()}
    else Object.assign(body, {targetId:pending.id, targetDigest:pending.targetDigest, decision, reason:reason.value.trim()})
    lock(true, false)
    status.textContent = '保存中…'
    try {
      const res = await fetch(draft ? '/api/v1/proposals' : '/api/v1/reviews', {
        method:'POST', headers:{'Content-Type':'application/json','X-SAEL-Session':session,'X-SAEL-Confirm':'yes'},
        body:JSON.stringify(body)
      })
      const result = await res.json()
      if (res.ok) {
        if(advance&&result.snapshotId){
          try{
            sessionStorage.setItem('sael:review-next:v1',JSON.stringify({
              projectId:snapshot.projectId,profileId,snapshotId:result.snapshotId,
              id:advance.id,sourceId:advance.sourceId||advance.id,kind:advance.kind
            }))
            const url=new URL(location.href), state=new URLSearchParams(url.hash.slice(1))
            state.set('rev',result.snapshotId)
            if(advance.sourceId?.startsWith('REQ-'))state.set('req',advance.sourceId);else state.delete('req')
            url.hash=state.toString();window.history.replaceState(window.history.state,'',url)
            location.reload()
            return
          }catch{}
        }
        status.textContent = '保存しました。' + result.data.recordId + '　最新版に切り替えて確認してください。'
        if ((draft && pending.origin === 'ai') || (!draft && pending.kind==='VerificationPattern'&&pending.extensions?.aiProposal)) window.dispatchEvent(new CustomEvent('sael:draft-saved',
          {detail:{recordId:result.data.recordId, snapshotId:result.snapshotId}}))
        lock(false, true)
      } else if (res.status === 409) {
        lock(false, true)
        confirm.checked=false
        status.textContent = '409 版競合　変更内容を確認し、最新版から操作してください。'
        const previous = pending
        let latest
        try{latest=await readReviewConflictSnapshot(fetch)}
        catch{add(status,'p','保存は拒否されました。最新版を取得できないため、再読み込みしてください。');return}
        let item = latest.records.find(r => r.id === pending.id), detailUnavailable=false
        if(!item&&latest.windowed&&!draft){
          const kind=pending.kind==='VerificationPattern'?'pattern':
            ['Requirement','VerificationObligation','Waiver'].includes(pending.kind)?'review-target':'trace'
          try{
            const detail=await fetch('/api/browse/'+latest.snapshotId+'/'+kind+'/'+pending.id)
            if(detail.ok)item=await detail.json()
            else if(detail.status!==404)detailUnavailable=true
          }catch{detailUnavailable=true}
        }
        add(status, 'p', '当初 ' + snapshotId.slice(0,12) + ' → 現在 ' + latest.snapshotId.slice(0,12))
        if (item) {
          add(status, 'p', '対象の版 ' + (previous.targetDigest||'').slice(0,12) + ' → ' + (item.targetDigest||'').slice(0,12))
          const diff=document.createElement('details')
          diff.open=true
          add(diff,'summary','対象の変更差分')
          for(const key of ['from','to','relation','role','rationale','anchors','reviewState','targetDigest','title','description','stimulus','expected','preconditions']){
            if(JSON.stringify(previous[key])===JSON.stringify(item[key]))continue
            add(diff,'strong',key)
            const display=value=>key==='reviewState'?(states[value]||value):
              JSON.stringify(value??null,null,2)
            add(diff,'pre','当初\n'+display(previous[key])+'\n現在\n'+display(item[key]))
          }
          status.append(diff)
          showReviewChanges(status, item)
        } else add(status,'p',detailUnavailable?'対象の変更差分を取得できません。最新版を再読み込みしてください。':
          '最新版に対象がありません。最新版を読み込んでください。')
        confirm.checked=false
      } else {
        confirm.checked = false
        lock(false, res.status === 401)
        status.textContent = result.message
      }
    } catch {
      if (!frozen) status.textContent = '保存結果を確認できません。再読み込みして履歴をご確認ください。'
      lock(false, true)
    }
  }

  el('new').onclick = () => mode(!proposal())
  el('preview-button').onclick = inspect
  target.onchange = () => { reason.value = ''; inspect() }
  fields.oninput = reset
  relation.onchange = destinations
  el('destination-search').oninput = fillDestinations
  to.onchange = ranges
  reason.oninput = () => { confirm.checked = false; update() }
  confirm.onchange = update
  el('approve').onclick = () => send('approved')
  el('approve-next').onclick = () => {const next=nextReviewTarget();if(next&&pending?.canApprove)send('approved',next)}
  el('reject').onclick = () => send('rejected')
  el('save').onclick = () => send()
  el('queue').onclick = () => {
    if (writing || frozen || revisionSourceStale || !proposal() || !pending || !confirm.checked || !reason.value.trim() || queue.length >= 100) return
    queue.push({...pending, rationale:(revisionOf?'範囲修正案 '+revisionOf+' · ':'')+reason.value.trim()})
    renderQueue()
    reason.value = ''
    reset()
    status.textContent = '保存待ちに追加しました。次の関連付けを選択できます。'
  }
  el('batch-confirm').onchange = update
  function showQueueExport(){
    const output=el('batch-export-text')
    output.value=reviewQueueExport(snapshotId,profileId,queue)
    output.disabled=false;output.hidden=false;output.focus();output.select()
  }
  el('batch-export').onclick=showQueueExport
  el('batch-save').onclick = async () => {
    if (writing || frozen || !queue.length || !el('batch-confirm').checked) return
    lock(true, false)
    status.textContent = '草案を一括検証・保存中…'
    try {
      const res = await fetch('/api/v1/proposal-batch', {
        method:'POST', headers:{'Content-Type':'application/json','X-SAEL-Session':session,'X-SAEL-Confirm':'yes'},
        body:JSON.stringify({expectedSnapshotId:snapshotId, profileId, records:queue})
      })
      const result = await res.json()
      if (res.ok) {
        status.textContent = result.data.recordIds.length + ' 件を保存しました。最新版を読み込んでください。'
        queue.length = 0
        renderQueue()
        lock(false, true)
      } else {
        status.textContent = result.message || '保存できませんでした。'
        lock(false, res.status === 409 || res.status === 401)
        if(res.status===409){
          status.textContent='409 版競合で保存は拒否されました。保存待ち草案をコピーしてから最新版を読み込んでください。'
          showQueueExport()
        }
        el('batch-confirm').checked = false
        update()
      }
    } catch {
      status.textContent = '保存結果を確認できません。最新版で履歴を確認してください。'
      lock(false, true)
    }
  }
  async function applySelection(selection) {
      const context=el('source-context')
      context.hidden=!selection
      context.textContent=''
      if(selection?.kind==='spec'){
        context.hidden=false
        context.textContent='仕様原文 '+selection.art+' · '+selection.range+' · '+
          (selection.linked?'要求 '+current.id+' の登録範囲内です。関連先RTLを選択してください。':
            '現在の要求の登録範囲外です。仕様の行番号から関連要求を選択してください。')
        if(selection.linked){relation.value='implemented_by';mode(true)}
        else mode(false)
      }else if(selection){
        context.hidden=false
        context.textContent='RTL原文 '+selection.art+' · '+selection.range
        relation.value='implemented_by'
        mode(true)
        const ticket=generation
        const loaded=await fillDestinations(selection.art)
        if(!loaded||ticket!==generation||!proposal()||to.value!==selection.art)return
        spans.value=selection.range
        inspect()
      }else mode(false)
  }
  el('capture').onpointerdown=event=>{if(event.pointerType==='mouse')event.preventDefault()}
  el('capture').onclick=()=>{
    if(frozen||writing||!current)return
    const selected=captureSelection()
    if(!selected){status.textContent='仕様本文またはRTL本文の範囲を選択してください。';return}
    if(getCurrent()?.id!==current.id){status.textContent='レビュー対象の要求を再選択してください。';return}
    applySelection(selected)
  }
  document.getElementById('review-open').onclick = () => {
    if (!frozen) {
      current = getCurrent()
      if (!current) return
      const direct = snapshot.grouped.get(current.id)||[]
      related = new Set(direct.filter(t => t.relation === 'verified_by').map(t => t.to.id))
      target.replaceChildren()
      setupVerifiedPages(current.id)
      for (const t of [...direct, ...Array.from(related).flatMap(id=>snapshot.grouped.get(id)||[])])
        target.add(new Option(states[t.reviewState] + ' · ' + t.id + ' → ' + endpoint(t.to) +
          (t.deferredAnchorCount ? ' · '+t.deferredAnchorCount+' 範囲' : ''), t.id))
      for (const item of db.patternsFor(current.id))
        target.add(new Option((states[item.reviewState]||item.reviewState||'候補')+' · パタン '+item.id+' · '+item.title,item.id))
      applySelection(getSelection())
    }
    showDock()
  }

  async function showCandidate(record) {
    current = getCurrent()
    if (!current || record?.origin !== 'ai' || record?.lifecycle !== 'draft')
      throw Error('表示できるAI候補ではありません。')
    related = new Set()
    reset()
    proposalMode = true
    revisionSourceStale=false
    fields.hidden = target.hidden = true
    el('new').hidden = true
    el('approve').hidden = el('reject').hidden = true
    el('save').hidden = false
    const ticket = generation
    try {
      await show(record, ticket)
    } catch (error) {
      if (ticket === generation) status.textContent = error.message
    }
    if (ticket === generation) showDock()
  }
  function showTrace(id,kind='Trace') {
    if (frozen || writing || dialog.open) return
    current = getCurrent()
    if (!current&&kind==='Trace') return
    related = new Set()
    resetVerifiedPages()
    target.replaceChildren(new Option(id, id))
    if(kind!=='Trace'&&!db.has(id))db.set(id,{id,kind})
    // inspect resolves the snapshot-pinned trace even when it is outside the window.
    reset()
    const ticket = generation
    proposalMode = false
    revisionSourceStale=false
    fields.hidden = true
    target.hidden = false
    el('source-context').hidden = true
    el('new').hidden = false
    el('new').textContent = '関連付けを提案'
    el('approve').hidden = el('reject').hidden = false
    el('save').hidden = el('queue').hidden = true
    showDock()
    ;(async()=>{
      try {
        let trace,preview=null
        if(['Requirement','VerificationObligation','Waiver'].includes(kind)){
          const response=await fetch('/api/browse/'+snapshotId+'/review-target/'+id,{signal:readController.signal})
          if(!response.ok)throw Error('レビュー対象を取得できません。')
          const record=await response.json()
          if(ticket===generation)showSourceRecord(record,ticket)
          return
        }
        if(snapshot.windowed){
          ;({trace,preview}=await loadTracePreview(id))
        }else{
          trace=db.get(id)
          if(!trace?.targetDigest){
            const response=await fetch('/api/browse/'+snapshotId+'/trace/'+id,{signal:readController.signal})
            if(!response.ok)throw Error('レビュー対象を取得できません。版を再確認してください。')
            trace=await response.json()
          }
        }
        if(ticket!==generation)return
        if(!db.has(id))db.set(id,{...trace,anchors:trace.anchors||[]})
        await show(trace,ticket,0,preview)
      } catch(error) {
        if(ticket===generation)status.textContent=error.message
      }
    })()
  }
  return {showCandidate, showTrace}
}
