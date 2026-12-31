import {statusBadge} from '../components/status-badge.mjs'
import {informationSection} from '../components/information-priority.mjs'
import {setInlineFeedback} from '../components/inline-feedback.mjs'
import {renderReviewEvidenceChecklist} from './review-evidence-checklist.mjs'
import {createReviewDraftHistory,createScopedReviewDraftStore} from './review-draft-history.mjs'
import {restoreDecisionFocus} from '../components/accessibility.mjs'
import {mountComparisonLayout} from '../features/workflow/comparison-layout.mjs'
import {changeNoticeKey,validChangeNotice} from './connection.mjs'

// Preview is the only keyboard shortcut that can invoke a review action.
// Composing text and browser/OS key combinations outside the dialog stay untouched.
export function reviewPreviewShortcut(event){
  return !event.defaultPrevented&&!event.isComposing&&event.keyCode!==229&&event.ctrlKey&&event.altKey&&
    !event.metaKey&&!event.shiftKey&&event.key==='Enter'
}

// Preserve the page's target order across decisions. A following page must be
// captured before committing at the boundary, while the policy is unchanged.
// Persisted decisions are corrected by a new REOPEN decision.
export function requiresReviewReopen(state){
  return state==='APPROVED'
}
export function nextReviewTarget(page,target,following=null){
  if(!page||!Array.isArray(page.items))return null
  const index=page.items.findIndex(row=>row.target===target)
  if(index<0)return null
  if(index+1<page.items.length)return {page,index:index+1}
  if(following&&following.policy===page.policy&&following.items?.length)return {page:following,index:0}
  return null
}

export function confirmedBulkTargets(targets,checked,commonConfirmed){
  if(!commonConfirmed||!Array.isArray(targets)||targets.length<2||
     new Set(targets).size!==targets.length||!targets.every(id=>checked.has(id)))return null
  return targets.filter(id=>checked.has(id))
}

// Each target retains its own evidence references in the bulk preview.
// Displaying evidence unlocks confirmation without confirming the target.
export function bulkEvidenceDisplayed(refs,displayed){
  return Array.isArray(refs)&&refs.length>0&&refs.every(ref=>typeof ref==='string'&&ref.length&&displayed.has(ref))
}

// A reference is available for confirmation only after every source line has
// been displayed, including pages reached with the shared excerpt controls.
export function excerptRangeCovered(pages,start,end){
  if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start>end)return false
  let next=start
  for(const [a,b] of [...pages].sort((x,y)=>x[0]-y[0])){
    if(a>next)return false
    if(b>=next)next=b+1
    if(next>end)return true
  }
  return false
}

// A refreshed queue may reorder rows. Restore only the same versioned target.
export function refreshedReviewIndex(items,previous){
  if(!previous||!Array.isArray(items))return -1
  return items.findIndex(row=>row.target===previous.target&&row.version===previous.version)
}

export function reviewConflict(row,page,policy){
  const latest=page?.items?.find(item=>item.target===row?.target)
  return !page?.fresh||page.policy!==policy||!latest||latest.version!==row.version
}

export function reviewDraftReapplyIndex(conflict,page,scope,metric){
  if(!conflict||!page?.fresh||page.policy!==conflict.policy||scope!==conflict.scope||metric!==conflict.metric)return -1
  return page.items?.findIndex(row=>row.target===conflict.target&&row.version===conflict.version)??-1
}

export function reviewFollowupText(followup){
  if(!followup||typeof followup.due!=='string'||typeof followup.owner!=='string')return ''
  return (followup.overdue?'期限超過 · ':'保留 · ')+followup.due+' · 担当 '+followup.owner
}

export function reviewSummaryText(s){
  if(!s||s.denominatorState!=='FIXED')return '期待集合が未確定、または失効しています。'
  const rate=n=>typeof n==='number'?(n*100).toFixed(1)+'%':'算出不可'
  return '期待 '+s.expected+' · 有効判断 '+s.valid+' · 承認 '+s.approved+' · 承認済み除外 '+s.excluded+
    ' · 残件 '+s.remaining+' · 処理率 '+rate(s.processedRate)+' · 承認率 '+rate(s.approvalRate)
}

export function setupHumanReview(button,{request,snapshot,resolveEvidence,jumpEvidence}){
  const d=document.createElement('dialog');d.className='decision-preview human-review-dialog'
  d.style.cssText='width:min(1250px,94vw);max-width:94vw;max-height:90vh;overflow:auto'
  d.setAttribute('aria-label','人間レビュー')
  d.innerHTML='<header><strong>人間レビュー</strong> <button data-close>閉じる</button></header>'+
    '<p data-review-context></p>'+
    '<p>ローカルポリシーに登録された担当者による判断を記録します。閲覧だけでは承認されません。</p>'+
    '<label>範囲 <select data-scope></select></label> <label>指標 <select data-metric></select></label> '+
    '<button data-load>取得</button> <button data-summary-read>全義務の集計</button>'+
    '<p data-summary role="status"></p><p role="status" data-status></p>'+
    '<details data-audit><summary>抜取監査</summary><p>指標の全対象から再現可能な標本を記録します。非標本は承認されません。担当者欄には登録済み担当者を入力してください。</p>'+
    '<label>件数 <input data-audit-size type="number" min="1" max="100" value="10"></label> '+
    '<label>Seed <input data-audit-seed maxlength="128"></label> <button data-audit-create>標本を記録</button> '+
    '<label>監査 ID <input data-audit-id maxlength="64"></label> <button data-audit-read>監査を取得</button>'+
    '<p data-audit-status role="status"></p><div data-audit-results></div></details>'+
    '<details data-receipt hidden><summary>直前の記録結果</summary><p data-receipt-state></p><div data-receipt-evidence></div></details>'+
    '<div data-review-layout style="display:grid;grid-template-columns:1fr 1fr;gap:1rem"><section style="max-height:50vh;overflow:auto">'+
    '<p>一覧内の上下キーで対象を移動できます。</p><div data-list></div><button data-prev>前のページ</button> <button data-next>次のページ</button></section>'+
    '<section><h3 data-target-heading>対象未選択</h3><div data-target-warnings role="status"></div>'+
    '<nav aria-label="レビュー対象の移動"><button data-item-prev>前の対象</button> <button data-item-next>次の対象</button></nav>'+
    '<p data-followup role="status"></p><details><summary>対象の詳細</summary><pre data-detail style="white-space:pre-wrap;max-height:180px;overflow:auto"></pre></details><div data-evidence></div>'+
    '<details data-conflict hidden open><summary>他の判断との競合</summary><p>入力中の下書きは保持されます。最新の対象と比較してください。</p>'+
    '<pre data-conflict-detail style="white-space:pre-wrap;max-height:180px;overflow:auto"></pre><button data-conflict-reload>一覧を再取得</button> '+
    '<button data-conflict-reapply disabled>最新の対象へ下書きを再適用</button></details>'+
    '<details data-history><summary>判断履歴（現行ポリシー）</summary><button data-history-load>履歴を取得</button> '+
    '<button data-history-older disabled>古い判断</button><pre data-history-result style="white-space:pre-wrap;max-height:180px;overflow:auto"></pre></details>'+
    '<details><summary>根拠の手動確認</summary><div data-review-checklist></div></details>'+
    '<section aria-label="根拠原文の比較"><nav><button data-excerpt-prev disabled>前の原文範囲</button> <span data-excerpt-position></span> <button data-excerpt-next disabled>次の原文範囲</button></nav><pre data-excerpt style="white-space:pre-wrap;max-height:180px;overflow:auto"></pre></section></section></div>'+
    '<section data-decision-band aria-label="判断操作">'+
    '<button data-reopen hidden>保存済み判断を訂正する</button><p data-reopen-note hidden>訂正理由を入力し、REOPEN を確認して記録してください。履歴は保持されます。</p>'+
    '<label>担当者 <input data-actor></label>'+
    '<label>判断 <select data-decision><option>APPROVE</option><option>REJECT</option><option>REQUEST_REANALYSIS</option>'+
    '<option>REQUEST_SPEC_CHANGE</option><option>REQUEST_EVIDENCE</option><option>DEFER</option><option>REOPEN</option></select></label>'+
    '<fieldset data-defer hidden><legend>保留の追跡</legend><label>期限 <input type="date" data-due></label> '+
    '<label>担当 <input data-owner></label></fieldset>'+
    '<label>理由 <textarea data-reason></textarea></label><div aria-label="未保存判断の履歴">'+
    '<button data-undo disabled>下書きを戻す</button> <button data-redo disabled>下書きをやり直す</button> '+
    '<button data-discard>この下書きを破棄</button></div>'+
    '<div data-decision-actions>'+
    '<button data-preview data-action-variant="secondary">判断を確認</button> <small>Ctrl+Alt+Enter で確認画面</small> <button data-commit data-action-variant="primary" aria-describedby="review-commit-help" disabled>記録</button> '+
    '<button data-commit-next data-action-variant="secondary" aria-describedby="review-commit-help" disabled>記録して次へ</button></div>'+
    '<small id="review-commit-help">対象と理由を確認し、判断の確認画面を開くと記録できます。</small></section>'+
    '<section><h3>一括承認</h3><p>分類と根拠が登録された同等対象のみ確認できます。担当者と理由は上の欄を使用します。</p>'+
    '<div data-bulk-basket></div><button type="button" data-bulk-clear>選択を解除</button>'+
    '<button data-bulk-preview>選択対象を確認</button><pre data-bulk-detail style="white-space:pre-wrap"></pre><div data-bulk-evidence></div>'+
    '<div data-bulk-targets></div><label><input type="checkbox" data-bulk-confirm> 共通根拠を確認した</label> '+
    '<button data-bulk-commit data-action-variant="primary" disabled>一括記録</button></section>'+
    '<section><h3>Gate 根拠</h3><label>Gate ID <input data-gate placeholder="GATE-014"></label> '+
    '<button data-gate-read>根拠を確認</button><pre data-gate-detail></pre></section>'
  document.body.append(d)
  const $=s=>d.querySelector(s), status=$('[data-status]'), sc=$('[data-scope]'), metric=$('[data-metric]')
  const panes=$('[data-review-layout]')
  $('[data-review-context]').textContent='Project '+(snapshot.projectId||'未記録')+' · Snapshot '+snapshot.snapshotId+
    ' · Profile '+(snapshot.profileId||'未記録')+(snapshot.instanceId?' · Instance '+snapshot.instanceId:'')
  mountComparisonLayout(document,panes,[...panes.children])
  let offset=0,next=null,chosen,chosenKey,token,seq=0,previewSeq=0,metricSeq=0,itemIndex=-1
  let draftStorage=null
  try{draftStorage=window.sessionStorage}catch{}
  const drafts=createScopedReviewDraftStore(draftStorage,snapshot.projectId,100,()=>{
    setInlineFeedback(status,'error','下書きの保存に失敗しました。現在の画面で入力を確認してください。')
  })
  const flushDrafts=()=>drafts.flush()
  window.addEventListener('pagehide',flushDrafts)
  const history=createReviewDraftHistory()
  let composing=false,revoked=false,focusEpoch=0,needsRefresh=false
  function onWorkChange(event){
    if(event.key!==changeNoticeKey||!validChangeNotice(event.newValue))return
    needsRefresh=true;seq++;clear()
    if(d.open)status.textContent='別の画面で変更が記録されました。下書きを保持しています。取得で一覧を更新してください。'
  }
  window.addEventListener('storage',onWorkChange)
  d.addEventListener('focusin',()=>focusEpoch++)
  const selected=new Map()
  let selectedGroup=null,bulkScope=null
  function syncBulkChoices(){
    for(const box of d.querySelectorAll('[data-bulk-choice]')){
      const checked=selected.has(box.dataset.target)
      box.checked=checked
      box.disabled=!checked&&(box.dataset.eligible!=='true'||selected.size>=100||
        (selectedGroup!==null&&box.dataset.group!==selectedGroup))
    }
    const basket=$('[data-bulk-basket]');basket.replaceChildren()
    const count=document.createElement('p');count.textContent='選択 '+selected.size+' / 100 件 · ページ移動後も保持'
    basket.append(count);$('[data-bulk-clear]').disabled=!selected.size
    for(const [id,member] of selected){
      const remove=document.createElement('button');remove.type='button'
      remove.textContent=id+' · v'+member.version+' を解除'
      remove.onclick=()=>{clearBulk();selected.delete(id);if(!selected.size)selectedGroup=null;syncBulkChoices()}
      basket.append(remove)
    }
  }
  $('[data-bulk-clear]').onclick=()=>{clearBulk();selected.clear();selectedGroup=null;syncBulkChoices()}
  let excerptController=null
  let queuePage=null,queueIdentity=null
  let bulkToken=null,bulkSeq=0,bulkBusy=false
  const bulkChecked=new Set()
  let currentExcerpt=null, onBulkExcerpt=null
  function clearExcerpt(){
    excerptController?.abort();currentExcerpt=null
    $('[data-excerpt]').textContent='';$('[data-excerpt-position]').textContent=''
    $('[data-excerpt-prev]').disabled=$('[data-excerpt-next]').disabled=true
  }
  async function showExcerpt(ref,first=null){
    excerptController?.abort();excerptController=new AbortController();const signal=excerptController.signal
    const preview=$('[data-excerpt]');preview.textContent='取得中…'
    $('[data-excerpt-prev]').disabled=$('[data-excerpt-next]').disabled=true
    $('[data-excerpt-position]').textContent=''
    try{
      const detail=await resolveEvidence?.(ref)
      if(signal.aborted)return
      if(!detail?.span||!detail.hash){preview.textContent='原文範囲を解決できません。';return}
      const s=detail.span,start=Math.max(s.startLine,Math.min(s.endLine,first??s.startLine)),end=Math.min(s.endLine,start+7)
      const path=[detail.artifact,detail.hash,start,start===s.startLine?s.startColumn:1,end,end===s.endLine?s.endColumn:1].join('/')
      const response=await request('/api/range/'+path,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('原文を取得できません。')
      const data=await response.json()
      if(!signal.aborted){
        currentExcerpt={ref,start,span:s}
        onBulkExcerpt?.({ref,start,end,span:s})
        preview.textContent=ref+' · L'+start+'\n'+data.text
        $('[data-excerpt-position]').textContent='L'+start+'–'+end+' / L'+s.startLine+'–'+s.endLine
        $('[data-excerpt-prev]').disabled=start===s.startLine;$('[data-excerpt-next]').disabled=end===s.endLine
        return true
      }
    }catch(error){if(!signal.aborted)preview.textContent=error.message}
  }
  $('[data-excerpt-prev]').onclick=()=>{if(currentExcerpt)showExcerpt(currentExcerpt.ref,Math.max(currentExcerpt.span.startLine,currentExcerpt.start-7))}
  $('[data-excerpt-next]').onclick=()=>{if(currentExcerpt)showExcerpt(currentExcerpt.ref,currentExcerpt.start+7)}
  function evidenceLinks(container,refs,compare=false){
    container.replaceChildren()
    delete container.dataset.selectedRef
    for(const ref of new Set(refs||[])){
      if(typeof ref!=='string')continue
      const b=document.createElement('button')
      b.textContent='根拠 '+ref
      b.onclick=async()=>{if(compare){container.dataset.selectedRef=ref;showExcerpt(ref);return}b.disabled=true
        try{const detail=await resolveEvidence?.(ref)
          if(!detail){b.title='現在のスナップショットで原文を解決できません';status.textContent=b.title;return}
          if(d.open&&remember()){d.close();jumpEvidence?.(detail)}
        }catch(e){status.textContent=e.message}finally{b.disabled=false}}
      container.append(b)
    }
    if(compare&&refs?.length){
      const jump=document.createElement('button');jump.textContent='選択原文へ移動'
      jump.onclick=async()=>{
        const ref=container.dataset.selectedRef
        if(!ref)return
        const detail=await resolveEvidence?.(ref)
        if(detail&&d.open&&remember()){d.close();jumpEvidence?.(detail)}
      }
      container.append(jump)
      showExcerpt(refs[0]);container.dataset.selectedRef=refs[0]
    }
  }
  const opt=(s,id,label)=>{const o=document.createElement('option');o.value=id;o.textContent=label;s.append(o)}
  function checkAccess(response){
    if(response.status===401||response.status===403){
      window.dispatchEvent(new Event('sael:permission-revoked'))
      throw Error('閲覧権限が失効しました。')
    }
  }
  async function get(mode,params){
    if(revoked)throw Error('閲覧権限が失効しました。')
    const q=new URLSearchParams({snapshot:snapshot.snapshotId,mode,...params})
    const r=await request('/api/v1/coverage-dashboard?'+q,{headers:{'X-SAEL-Session':snapshot.session||''}})
    checkAccess(r)
    if(!r.ok)throw Error('指標一覧を取得できません。')
    const data=await r.json()
    if(revoked)throw Error('閲覧権限が失効しました。')
    return data.data
  }
  async function post(operation,payload){
    if(revoked)throw Error('閲覧権限が失効しました。')
    const r=await request('/api/v1/human-review-action',{method:'POST',headers:{'Content-Type':'application/json',
      'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify({snapshot:snapshot.snapshotId,scope:sc.value,operation,payload})})
    checkAccess(r)
    if(!r.ok){const e=await r.json().catch(()=>({}));throw Error(e.error||'操作を完了できません ('+r.status+')')}
    const data=await r.json()
    if(revoked)throw Error('閲覧権限が失効しました。')
    return data.data
  }
  let auditSeq=0
  function auditContext(){return JSON.stringify([sc.value,metric.value])}
  function showAudit(result){
    $('[data-audit-id]').value=result.id
    $('[data-audit-status]').textContent=result.method+' · 母集団 '+result.populationCount+' · 標本 '+result.sample.length+
      ' · Seed '+result.seed+' · 担当 '+result.actor+' · 非標本の承認なし'+(result.fresh===false?' · 旧版':'')
    const list=$('[data-audit-results]');list.replaceChildren()
    for(const row of result.results||[]){
      const b=document.createElement('button');b.textContent=row.target+' · '+row.state+' · 確認'
      b.onclick=async()=>{
        const context=auditContext()
        try{
          const page=await post('page',{metric:metric.value,target:row.target})
          if(context!==auditContext()||!d.open)return
          offset=0;await load('first',page)
        }catch(e){status.textContent=e.message}
      }
      const line=document.createElement('div');line.append(b)
      const check=document.createElement('button');check.textContent=row.checked?'監査確認済み':'判断版を監査確認として記録'
      check.disabled=!result.fresh||!row.version||row.checked===true
      check.onclick=async()=>{
        check.disabled=true
        try{
          await post('sample-check',{metric:metric.value,id:result.id,target:row.target,version:row.version,
            actor:$('[data-actor]').value.trim()})
          await auditOperation(false)
        }catch(e){$('[data-audit-status]').textContent=e.message;check.disabled=false}
      }
      line.append(check);list.append(line)
    }
  }
  async function auditOperation(create){
    const ticket=++auditSeq,context=auditContext(),m=metric.value,out=$('[data-audit-status]')
    if(!m||!sc.value){out.textContent='範囲と指標を選択してください。';return}
    out.textContent='取得中…';$('[data-audit-results]').replaceChildren()
    try{
      const result=create?await post('sample-create',{metric:m,actor:$('[data-actor]').value.trim(),
        size:Number($('[data-audit-size]').value),seed:$('[data-audit-seed]').value}):
        await post('sample-read',{metric:m,id:$('[data-audit-id]').value.trim()})
      const full=create?await post('sample-read',{metric:m,id:result.id}):result
      if(ticket===auditSeq&&context===auditContext()&&d.open)showAudit(full)
    }catch(e){if(ticket===auditSeq&&context===auditContext())out.textContent=e.message}
  }
  $('[data-audit-create]').onclick=()=>auditOperation(true)
  $('[data-audit-read]').onclick=()=>auditOperation(false)
  function clearAudit(){auditSeq++;$('[data-audit-status]').textContent='';$('[data-audit-results]').replaceChildren();$('[data-audit-id]').value=''}
  function clearBulk(){bulkSeq++;bulkToken=null;onBulkExcerpt=null;bulkChecked.clear();$('[data-bulk-commit]').disabled=true
    $('[data-bulk-confirm]').checked=false;$('[data-bulk-detail]').textContent='';$('[data-bulk-evidence]').replaceChildren()
    $('[data-bulk-targets]').replaceChildren()}
  function updateBulkConfirmation(){
    $('[data-bulk-commit]').disabled=!bulkToken||
      !confirmedBulkTargets(bulkToken.targets,bulkChecked,$('[data-bulk-confirm]').checked)
  }
  function clear(){previewSeq++;token=null;$('[data-commit]').disabled=$('[data-commit-next]').disabled=true;clearBulk()}
  function showReceipt(target,result,refs){
    const receipt=$('[data-receipt]')
    receipt.hidden=false
    $('[data-receipt-state]').textContent=target+' · 版 '+result.version+' · '+result.state
    evidenceLinks($('[data-receipt-evidence]'),refs)
  }
  function remember(){
    if(!revoked&&chosenKey){
      const value=draftValue()
      if(value.decision==='APPROVE'&&!value.reason&&!value.due&&!value.owner)drafts.delete(chosenKey)
      else if(!drafts.set(chosenKey,value)){
        status.textContent='下書き容量を超えました。現在の入力を記録または整理してください。'
        return false
      }
    }
    return true
  }
  function draftValue(){return {decision:$('[data-decision]').value,reason:$('[data-reason]').value,
    due:$('[data-due]').value,owner:$('[data-owner]').value}}
  function updateReopen(){
    const required=!!chosen&&requiresReviewReopen(chosen.state)
    $('[data-reopen]').hidden=!required
    $('[data-reopen-note]').hidden=!required
  }
  $('[data-reopen]').onclick=()=>{
    if(!chosen||!requiresReviewReopen(chosen.state))return
    $('[data-decision]').value='REOPEN';recordDraft()
    $('[data-reason]').focus()
  }
  function updateDefer(){ $('[data-defer]').hidden=$('[data-decision]').value!=='DEFER' }
  function restoreDraft(value){
    $('[data-decision]').value=value?.decision||'APPROVE';$('[data-reason]').value=value?.reason||''
    $('[data-due]').value=value?.due||'';$('[data-owner]').value=value?.owner||'';updateDefer()
  }
  function historyControls(){
    const state=history.available(chosenKey)
    $('[data-undo]').disabled=!state.undo;$('[data-redo]').disabled=!state.redo
  }
  function recordDraft(){
    clear();remember()
    if(chosenKey&&!composing)history.record(chosenKey,draftValue())
    historyControls()
  }
  function moveDraft(delta){
    const value=history.move(chosenKey,delta)
    if(!value)return
    clear();restoreDraft(value)
    remember();historyControls()
  }
  $('[data-undo]').onclick=()=>moveDraft(-1)
  $('[data-redo]').onclick=()=>moveDraft(1)
  $('[data-discard]').onclick=()=>{
    if(!chosenKey||!window.confirm('この対象の未保存の判断を破棄しますか？'))return
    drafts.delete(chosenKey);history.clear(chosenKey);clear();restoreDraft(null);historyControls()
  }
  $('[data-reason]').addEventListener('compositionstart',()=>{composing=true})
  $('[data-reason]').addEventListener('compositionend',()=>{composing=false;recordDraft()})
  d.addEventListener('keydown',e=>{
    if(reviewPreviewShortcut(e)&&!composing&&chosen&&!needsRefresh&&!$('[data-preview]').disabled){
      e.preventDefault();e.stopPropagation();$('[data-preview]').click();return
    }
    if(e.isComposing||composing||e.keyCode===229||!(e.ctrlKey||e.metaKey)||e.altKey||
       !e.target.matches('[data-reason],[data-decision],[data-due],[data-owner],[data-undo],[data-redo]'))return
    const key=e.key.toLowerCase()
    if(key!=='z'&&key!=='y')return
    e.preventDefault();moveDraft(key==='y'||e.shiftKey?1:-1)
  })
  let historyBefore=null,historySeq=0
  let conflictSeq=0,conflictTarget=null
  function resetConflict(){
    conflictSeq++;conflictTarget=null;$('[data-conflict]').hidden=true;$('[data-conflict-detail]').textContent=''
    $('[data-conflict-reapply]').disabled=true
  }
  async function inspectConflict(row){
    const ticket=++conflictSeq,scope=sc.value,m=metric.value
    try{
      const page=await post('page',{metric:m,target:row.target})
      if(ticket!==conflictSeq||chosen!==row||scope!==sc.value||m!==metric.value)return
      const latest=page.items?.[0]
      if(reviewConflict(row,page,queuePage?.policy)){
        clear();needsRefresh=true;$('[data-conflict]').hidden=false
        const canReapply=page.fresh&&page.policy===queuePage?.policy&&latest&&latest.version!==row.version
        conflictTarget=canReapply?{target:row.target,version:latest.version,policy:page.policy,scope,metric:m}:null
        $('[data-conflict-reapply]').disabled=!conflictTarget
        $('[data-conflict-detail]').textContent=JSON.stringify({target:row.target,
          displayed:{version:row.version,state:row.state,refs:row.refs},
          local:draftValue(),
          current:latest?{version:latest.version,state:latest.state,refs:latest.refs,policy:page.policy}:null,
          fresh:page.fresh},null,2)
        status.textContent='対象が変更されました。下書きを保持しています。一覧を再取得してください。'
      }
    }catch{}
  }
  $('[data-conflict-reload]').onclick=()=>{if(remember()){resetConflict();void load()}}
  $('[data-conflict-reapply]').onclick=async()=>{
    const conflict=conflictTarget
    if(!conflict||!remember())return
    const local=draftValue()
    $('[data-conflict-reapply]').disabled=true
    d.inert=true
    try{await load()}finally{d.inert=false}
    if(sc.value!==conflict.scope||metric.value!==conflict.metric||!queuePage?.fresh||queuePage.policy!==conflict.policy){
      status.textContent='対象範囲が変更されました。旧版の下書きは保持しています。';return
    }
    const index=reviewDraftReapplyIndex(conflict,queuePage,sc.value,metric.value)
    const button=[...$('[data-list]').querySelectorAll('button')][index]
    if(!button){status.textContent='最新対象を一覧で確認してください。旧版の下書きは保持しています。';return}
    button.click()
    if(chosen?.target!==conflict.target||chosen.version!==conflict.version)return
    if(drafts.get(chosenKey)){
      status.textContent='最新版に別の下書きがあります。上書きせず現在の下書きを表示しました。';return
    }
    restoreDraft(local);recordDraft()
    status.textContent='最新の対象へ下書きをコピーしました。根拠を再確認してから判断を記録してください。'
  }
  function resetDecisionHistory(){
    historySeq++;historyBefore=null;$('[data-history-result]').textContent='';$('[data-history-older]').disabled=true
  }
  async function readDecisionHistory(before=null){
    if(!chosen)return
    const row=chosen,seq=++historySeq
    $('[data-history-result]').textContent='取得中…';$('[data-history-older]').disabled=true
    try{
      const r=await post('history',{metric:metric.value,target:row.target,...(before==null?{}:{before})})
      if(seq!==historySeq||chosen!==row)return
      historyBefore=r.nextBefore
      $('[data-history-result]').textContent=r.items.length?JSON.stringify(r.items,null,2):'記録なし'
      $('[data-history-older]').disabled=historyBefore==null
    }catch(e){if(seq===historySeq)$('[data-history-result]').textContent=e.message}
  }
  $('[data-history-load]').onclick=()=>readDecisionHistory()
  $('[data-history-older]').onclick=()=>{if(historyBefore!=null)readDecisionHistory(historyBefore)}
  function selectRow(row,button){
    if(!remember())return
    resetConflict();resetDecisionHistory();chosen=row;updateReopen();chosenKey=JSON.stringify([snapshot.snapshotId,snapshot.profileId,sc.value,metric.value,row.target,row.version]);clear()
    $('[data-target-heading]').textContent=row.target+' · 版 '+row.version+' · '+row.state
    const warnings=$('[data-target-warnings]');warnings.replaceChildren()
    function note(text){
      const p=document.createElement('p');p.className='inline-feedback';p.dataset.feedbackKind='warning';p.textContent=text
      warnings.append(informationSection(document,{level:'L1',critical:true,label:'判断前の確認事項',content:p}))
    }
    if(Array.isArray(row.missingEvidence)&&row.missingEvidence.length)
      note('必須根拠の不足 · '+row.missingEvidence.join(', '))
    if(row.queue?.blocked){
      const blocked=(row.queue.dependencies||[]).filter(dep=>dep.state!=='APPROVED')
      note('上流の承認待ち · '+blocked.map(dep=>dep.target+' ('+dep.state+')').join(', '))
    }
    if(Array.isArray(row.roles)&&row.roles.length){
      const roles=document.createElement('p');roles.textContent='必要なレビュー役割 · '+row.roles.join(', ');warnings.append(roles)
    }
    clearExcerpt()
    itemIndex=[...$('[data-list]').querySelectorAll('button')].indexOf(button)
    updateNavigation()
    const draft=drafts.get(chosenKey)
    restoreDraft(draft)
    history.seed(chosenKey,draftValue());historyControls()
    $('[data-detail]').textContent=JSON.stringify(row,null,2)
    $('[data-followup]').textContent=reviewFollowupText(row.followup)
    evidenceLinks($('[data-evidence]'),row.refs,true)
    renderReviewEvidenceChecklist($('[data-review-checklist]'),row,async ref=>{
      if(chosen!==row)return false
      $('[data-evidence]').dataset.selectedRef=ref
      return await showExcerpt(ref)===true
    })
    for(const b of $('[data-list]').querySelectorAll('button'))b.setAttribute('aria-current',String(b===button))
  }
  function updateNavigation(){
    const count=$('[data-list]').querySelectorAll('button').length
    $('[data-item-prev]').disabled=itemIndex<0||(itemIndex===0&&offset===0)
    $('[data-item-next]').disabled=itemIndex<0||(itemIndex===count-1&&next==null)
  }
  async function moveItem(delta){
    const buttons=[...$('[data-list]').querySelectorAll('button')]
    if(itemIndex<0)return
    const target=buttons[itemIndex+delta]
    if(target){target.click();if(target.getAttribute('aria-current')==='true')target.focus();return}
    if(delta>0&&next!=null){offset=next;await load('first')}
    else if(delta<0&&offset>0){offset=Math.max(0,offset-50);await load('last')}
  }
  $('[data-item-prev]').onclick=()=>moveItem(-1)
  $('[data-item-next]').onclick=()=>moveItem(1)
  async function metrics(){
    const id=++metricSeq;clear();metric.replaceChildren()
    if(!sc.value)return
    const data=await get('overview',{scope:sc.value})
    if(id!==metricSeq)return
    for(const c of data.cards)for(const s of c.snapshots)if(s.status==='PUBLISHED')opt(metric,s.snapshotId,c.family+' '+s.axis)
  }
  async function load(selectEdge,supplied=null){
    const initialFocusEpoch=focusEpoch
    $('[data-summary]').textContent=''
    const identity=JSON.stringify([snapshot.snapshotId,snapshot.profileId,sc.value,metric.value,offset])
    const previous=!selectEdge&&identity===queueIdentity&&chosen?{target:chosen.target,version:chosen.version}:null
    const list=$('[data-list]'),scroll=list.parentElement.scrollTop
    const focused=previous&&list.contains(document.activeElement)
    if(!remember())return
    const id=++seq;clear();clearExcerpt();chosen=null;chosenKey=null;itemIndex=-1;updateReopen();updateNavigation();$('[data-detail]').textContent='';$('[data-evidence]').replaceChildren();$('[data-list]').replaceChildren()
    queuePage=null;queueIdentity=null;$('[data-followup]').textContent=''
    $('[data-target-heading]').textContent='対象未選択';$('[data-target-warnings]').replaceChildren()
    $('[data-review-checklist]').replaceChildren()
    status.textContent='取得中…'
    try{
      if(!sc.options.length){
        const data=await get('overview',{})
        if(id!==seq)return
        for(const s of data.scopes)opt(sc,s.scopeId,s.scopeId)
        await metrics()
      }
      if(id!==seq)return
      if(!metric.value){status.textContent='公開済み指標がありません。';return}
      const scopeKey=JSON.stringify([snapshot.snapshotId,snapshot.profileId,sc.value,metric.value])
      if(scopeKey!==bulkScope){selected.clear();selectedGroup=null;bulkScope=scopeKey}
      const data=supplied||await post('page',{metric:metric.value,offset})
      if(id!==seq)return
      needsRefresh=!data.fresh
      queuePage=data
      queueIdentity=identity
      for(const row of data.items){
        const prior=selected.get(row.target)
        if(prior&&(prior.version!==row.version||!row.bulk?.eligible||row.bulk.group!==selectedGroup)){
          selected.delete(row.target)
          if(!selected.size)selectedGroup=null
        }
        const b=document.createElement('button');b.textContent=row.target+' ';b.append(statusBadge(document,row.state))
        b.style.display='block';b.onclick=()=>selectRow(row,b)
        b.onkeydown=e=>{
          if(!['ArrowUp','ArrowDown'].includes(e.key)||e.isComposing||e.keyCode===229||e.altKey||e.ctrlKey||e.metaKey)return
          const buttons=[...$('[data-list]').querySelectorAll('button')],i=buttons.indexOf(b)
          const adjacent=buttons[i+(e.key==='ArrowDown'?1:-1)]
          if(adjacent){e.preventDefault();adjacent.click();if(adjacent.getAttribute('aria-current')==='true')adjacent.focus()}
          else if((e.key==='ArrowDown'&&next!=null)||(e.key==='ArrowUp'&&offset>0)){
            e.preventDefault();moveItem(e.key==='ArrowDown'?1:-1)
          }
        }
        const box=document.createElement('input');box.type='checkbox';box.setAttribute('aria-label',row.target+' を一括選択')
        box.dataset.bulkChoice='';box.dataset.target=row.target;box.dataset.eligible=String(row.bulk?.eligible===true)
        box.dataset.group=row.bulk?.group||''
        box.onchange=()=>{clearBulk();if(box.checked&&selected.size<100){selectedGroup=box.dataset.group;selected.set(row.target,{target:row.target,version:row.version})}
          else{selected.delete(row.target);if(!selected.size)selectedGroup=null}syncBulkChoices()}
        const hint=document.createElement('small')
        hint.textContent=row.bulk?.eligible?'一括候補 · 群 '+row.bulk.group.slice(0,8):'一括対象外 · '+(row.bulk?.reason||'適格性未確認')
        const line=document.createElement('div');line.append(box,b,hint);$('[data-list]').append(line)
        const followup=reviewFollowupText(row.followup)
        if(followup){const note=document.createElement('small');note.textContent=followup;line.append(note)}
      }
      syncBulkChoices()
      next=data.nextOffset;$('[data-next]').disabled=next==null;$('[data-prev]').disabled=!offset
      updateNavigation()
      if(selectEdge){
        const buttons=[...$('[data-list]').querySelectorAll('button')]
        const b=selectEdge==='first'?buttons[0]:buttons.at(-1)
        if(b){b.click();if(focusEpoch===initialFocusEpoch&&b.getAttribute('aria-current')==='true')b.focus()}
      }else if(previous){
        const index=refreshedReviewIndex(data.items,previous)
        const b=[...list.querySelectorAll('button')][index]
        if(b){
          b.click();list.parentElement.scrollTop=scroll
          if(focused&&focusEpoch===initialFocusEpoch)b.focus({preventScroll:true})
        }
      }
      status.textContent='Policy '+data.policy+(data.fresh?'':' · STALE')
    }catch(e){if(id===seq)status.textContent=e.message}
  }
  $('[data-preview]').onclick=async()=>{
    clear()
    if(needsRefresh){status.textContent='一覧を再取得してから判断を確認してください。';return}
    if(!chosen){status.textContent='対象を選択してください。';return}
    if(requiresReviewReopen(chosen.state)&&$('[data-decision]').value!=='REOPEN'){
      status.textContent='保存済み判断は先に REOPEN で訂正してください。';return
    }
    if($('[data-decision]').value==='REOPEN'&&!$('[data-reason]').value.trim()){
      status.textContent='訂正理由を入力してください。';return
    }
    const ticket=previewSeq
    const payload={metric:metric.value,target:chosen.target,version:chosen.version,actor:$('[data-actor]').value,
      decision:$('[data-decision]').value,reason:$('[data-reason]').value,key:crypto.randomUUID()}
    if(payload.decision==='DEFER')Object.assign(payload,{due:$('[data-due]').value,owner:$('[data-owner]').value})
    try{const r=await post('preview',payload);if(ticket!==previewSeq)return
      token={...payload,previewDigest:r.previewDigest}
      status.textContent='記録予定 '+r.state;$('[data-commit]').disabled=false
      $('[data-commit-next]').disabled=!(nextReviewTarget(queuePage,chosen.target)||next!=null)
    }catch(e){if(ticket===previewSeq){status.textContent=e.message;void inspectConflict(chosen)}}
  }
  async function commitReview(advance=false){
    if(needsRefresh||!token||!chosen||!queuePage)return
    const origin=d.contains(document.activeElement)?document.activeElement:null
    const p=token,key=chosenKey,page=queuePage,target=chosen.target,scope=sc.value,m=metric.value
    let committed=false,focusNext=false
    clear();d.inert=true
    try{
      let following=null
      if(advance&&!nextReviewTarget(page,target)&&next!=null){
        following=await post('page',{metric:m,offset:next})
        if(!following.fresh||following.policy!==page.policy||!following.items.length)
          throw Error('次ページの条件が変更されました。対象を再取得してください。')
      }
      const destination=advance?nextReviewTarget(page,target,following):null
      if(advance&&!destination)throw Error('次の対象がありません。')
      if(scope!==sc.value||m!==metric.value||page!==queuePage)throw Error('対象範囲が変更されました。')
      let result
      try{result=await post('commit',p)}
      catch(error){
        // A lost response may follow a successful commit. Check the exact
        // preview and key before allowing another submission.
        let receipt=null
        try{receipt=await post('receipt',{metric:m,target,key:p.key,previewDigest:p.previewDigest})}catch{}
        if(!receipt?.found)throw error
        result=receipt
        needsRefresh=true
      }
      committed=true
      if(selected.delete(target)){if(!selected.size)selectedGroup=null;syncBulkChoices()}
      showReceipt(target,result,chosen.refs)
      $('[data-summary]').textContent=''
      summarySeq++
      chosen.version=result.version;chosen.state=result.state;updateReopen()
      $('[data-target-heading]').textContent=target+' · 版 '+result.version+' · '+result.state
      const currentButton=[...$('[data-list]').querySelectorAll('button')][itemIndex]
      if(currentButton){currentButton.replaceChildren(document.createTextNode(chosen.target+' '),statusBadge(document,result.state))}
      drafts.delete(key);history.clear(key)
      chosenKey=JSON.stringify([snapshot.snapshotId,snapshot.profileId,scope,m,target,result.version])
      restoreDraft(null);history.seed(chosenKey,draftValue());historyControls()
      $('[data-detail]').textContent=JSON.stringify(chosen,null,2)
      if(destination&&!needsRefresh){
        if(destination.page!==page){offset=next;await load('first',destination.page)}
        else{
          const b=[...$('[data-list]').querySelectorAll('button')][destination.index]
          b?.click()
        }
        focusNext=chosen?.target===destination.page.items[destination.index]?.target
      }
      status.textContent='記録しました · '+target+(needsRefresh?' · 一覧を再取得してください':focusNext?' · 次の対象を表示':destination?' · 次の対象を再取得してください':'')
    }catch(e){
      if(!committed&&!needsRefresh&&page===queuePage){
        token=p;$('[data-commit]').disabled=false
        $('[data-commit-next]').disabled=!(nextReviewTarget(page,target)||next!=null)
      }
      status.textContent=e.message+' · 判断内容は保持しています。'
      if(!committed&&chosen)void inspectConflict(chosen)
    }
    finally{
      d.inert=false
      const destination=focusNext?$('[data-list] button[aria-current="true"]'):null
      restoreDecisionFocus(origin,status,document,destination)
    }
  }
  $('[data-commit]').onclick=()=>commitReview(false)
  $('[data-commit-next]').onclick=()=>commitReview(true)
  $('[data-bulk-preview]').onclick=async()=>{
    if(needsRefresh){status.textContent='一覧を再取得してから判断を確認してください。';return}
    clearBulk();if(selected.size<2){status.textContent='同等対象を 2 件以上選択してください。';return}
    const ticket=bulkSeq,p={metric:metric.value,members:[...selected.values()],actor:$('[data-actor]').value,
      reason:$('[data-reason]').value,key:crypto.randomUUID()}
    try{const r=await post('bulk-preview',p);if(ticket!==bulkSeq)return
      bulkToken={...p,previewDigest:r.previewDigest,targets:r.targets}
      const classification=Object.entries(r.classification||{}).map(([k,v])=>
        k+' · '+(typeof v==='string'?v:JSON.stringify(v))).join('\n')
      $('[data-bulk-detail]').textContent='対象 '+r.targets.length+' 件 · 共通分類\n'+(classification||'分類情報なし')+
        '\n共通根拠 '+(r.commonEvidence||[]).join(', ')
      const visited=new Map(), refreshers=[]
      onBulkExcerpt=({ref,start,end,span})=>{
        if(!visited.has(ref))visited.set(ref,{pages:new Map(),start:span.startLine,end:span.endLine})
        visited.get(ref).pages.set(start,end)
        const entry=visited.get(ref)
        if(excerptRangeCovered(entry.pages,entry.start,entry.end))displayedRefs.add(ref)
        for(const refresh of refreshers)refresh()
      }
      const displayedRefs=new Set()
      for(const target of r.targets){
        const section=document.createElement('section'), title=document.createElement('strong')
        title.textContent=target;section.append(title)
        const detail=r.targetDetails?.[target]
        if(detail){
          const diff=document.createElement('p')
          diff.textContent='版 '+detail.version+' · 重大度 '+detail.severity+
            ' · 共通外の根拠 '+(detail.nonCommonEvidence||[]).join(', ')
          section.append(diff)
        }
        const refs=Array.isArray(r.evidence?.[target])?r.evidence[target]:[]
        const excerpt=document.createElement('pre')
        excerpt.style.cssText='white-space:pre-wrap;max-height:180px;overflow:auto'
        const label=document.createElement('label'), box=document.createElement('input')
        box.type='checkbox';box.disabled=true;box.onchange=()=>{
          if(box.checked)bulkChecked.add(target);else bulkChecked.delete(target)
          updateBulkConfirmation()
        }
        const refresh=()=>{
          box.disabled=!bulkEvidenceDisplayed(refs,displayedRefs)
          if(box.disabled){box.checked=false;bulkChecked.delete(target)}
          updateBulkConfirmation()
        }
        refreshers.push(refresh)
        for(const ref of refs){
          const open=document.createElement('button');open.type='button';open.textContent='根拠 '+ref
          open.onclick=async()=>{
            const shown=await showExcerpt(ref)
            if(ticket!==bulkSeq)return
            if(shown){
              excerpt.textContent='原文の続きは共通の原文欄の前後ボタンで確認してください。'
            }else{
              excerpt.textContent='原文を取得できません。'
            }
            refresh()
          }
          section.append(open)
        }
        if(!refs.length)section.append(document.createTextNode(' · 根拠未解決'))
        label.append(box,document.createTextNode(' '+target+' の根拠と適格性を確認'))
        section.append(excerpt,label);$('[data-bulk-targets]').append(section)
      }
      updateBulkConfirmation()
    }catch(e){if(ticket===bulkSeq)status.textContent=e.message}
  }
  $('[data-bulk-confirm]').onchange=updateBulkConfirmation
  $('[data-bulk-commit]').onclick=async()=>{
    const targets=bulkToken&&confirmedBulkTargets(bulkToken.targets,bulkChecked,$('[data-bulk-confirm]').checked)
    if(needsRefresh||!targets||bulkBusy)return
    const {targets:ignored,...payload}=bulkToken
    const p={...payload,commonConfirmed:true,confirmedTargets:targets}
    const origin=d.contains(document.activeElement)?document.activeElement:null
    bulkBusy=true;d.inert=true
    try{
      let result
      try{result=await post('bulk-commit',p)}
      catch(error){
        let receipt=null
        try{
          const {metric,members,actor,reason,key,previewDigest}=p
          receipt=await post('bulk-receipt',{metric,members,actor,reason,key,previewDigest})
        }catch{}
        if(!receipt?.found)throw error
        result=receipt;needsRefresh=true
      }
      if(result.applied===true&&Array.isArray(result.targets)){
        const receipt=$('[data-receipt]');receipt.hidden=false
        $('[data-receipt-state]').textContent='一括承認 · '+result.targets.length+' 件 · '+result.targets.join(', ')
        evidenceLinks($('[data-receipt-evidence]'),Object.values(result.evidence||{}).flat())
      }
      clearBulk();selected.clear();selectedGroup=null;await load()
    }
    catch(e){status.textContent=e.message+' · 同じ確認内容と記録キーを保持しています。再試行できます。'}
    finally{bulkBusy=false;d.inert=false;restoreDecisionFocus(origin,status)}
  }
  $('[data-gate-read]').onclick=async()=>{
    const m=metric.value,s=sc.value,g=$('[data-gate]').value
    try{const r=await post('gate-input',{metric:m,gateId:g})
      if(m!==metric.value||s!==sc.value)return
      $('[data-gate-detail]').textContent=JSON.stringify({denominatorState:r.denominatorState,
        expected:r.expected?.length,approved:r.approved?.length,expectedSetDigest:r.expectedSetDigest,
        evidenceRefs:r.evidenceRefs},null,2)
    }catch(e){status.textContent=e.message}
  }
  let summarySeq=0
  $('[data-summary-read]').onclick=async()=>{
    const m=metric.value,s=sc.value,id=++summarySeq,loadId=seq
    const out=$('[data-summary]')
    if(!m||!s){out.textContent='範囲と指標を選択してください。';return}
    out.textContent='集計中…'
    try{
      const r=await post('summary',{metric:m})
      if(id===summarySeq&&loadId===seq&&m===metric.value&&s===sc.value){
        const states=Object.entries(r.states||{}).map(([k,v])=>k+' '+v).join(' · ')
        out.textContent=reviewSummaryText(r)+(states?' · '+states:'')
      }
    }catch(e){if(id===summarySeq&&loadId===seq)out.textContent=e.message}
  }
  $('[data-actor]').oninput=()=>{clear();remember()}
  for(const s of ['[data-reason]','[data-decision]','[data-due]','[data-owner]'])$(s).oninput=()=>{updateDefer();recordDraft()}
  sc.onchange=async()=>{clearAudit();offset=0;try{await metrics();load()}catch(e){status.textContent=e.message}}
  metric.onchange=()=>{clearAudit();offset=0;load()}
  $('[data-load]').onclick=()=>{offset=0;load()}
  $('[data-prev]').onclick=()=>{offset=Math.max(0,offset-50);load()}
  $('[data-next]').onclick=()=>{if(next!=null){offset=next;load()}}
  $('[data-close]').onclick=()=>{if(remember())d.close()}
  d.addEventListener('cancel',e=>{if(!remember())e.preventDefault()})
  d.addEventListener('close',()=>{remember();drafts.flush();seq++;metricSeq++;clearAudit();clearExcerpt();clear()
    selected.clear();selectedGroup=null;bulkScope=null})
  window.addEventListener('sael:permission-revoked',()=>{
    revoked=true;seq++;metricSeq++;summarySeq++;window.removeEventListener('pagehide',flushDrafts)
    window.removeEventListener('storage',onWorkChange)
    drafts.clear();history.clearAll();selected.clear()
    $('[data-receipt-state]').textContent='';$('[data-receipt-evidence]').replaceChildren()
    chosen=null;chosenKey=null;queuePage=null;clearExcerpt();clear()
    for(const input of d.querySelectorAll('input,textarea'))input.value=''
    if(d.open)d.close()
    d.remove();button.disabled=true
  },{once:true})
  button.onclick=()=>{if(revoked)return;d.showModal();load()}
}
