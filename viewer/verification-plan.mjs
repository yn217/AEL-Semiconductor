const labels={not_assessed:'未評価',candidate:'候補',applicable:'適用',NA:'承認済み対象外',conflict:'競合'}

export function setupVerificationPlan(button,{request,snapshot,openRequirement}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview verification-plan'
  dialog.setAttribute('aria-label','検証計画の観点一覧')
  dialog.innerHTML='<header><strong>検証計画 · 観点適用一覧</strong><button data-close>閉じる</button></header>'+
    '<p>leaf 要求の受入条件と17観点の独立判定台帳を表示します。セルを選ぶと根拠と判定を確認できます。検証実行の合格は示しません。</p>'+
    '<p role="status"></p><div class="decision-scroll"><table><thead></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav>'+
    '<section data-detail aria-label="選択した観点"></section>'
  document.body.append(dialog)
  const $=selector=>dialog.querySelector(selector)
  let controller=null,detailController=null,history=[],cursor=null,following=null
  async function page(token){
    controller?.abort()
    detailController?.abort()
    const active=new AbortController()
    controller=active;cursor=token;following=null
    $('tbody').replaceChildren();$('thead').replaceChildren();$('[data-detail]').replaceChildren()
    $('[data-prev]').disabled=!history.length;$('[data-next]').disabled=true
    $('[data-page]').textContent=(history.length+1)+' ページ'
    $('[role=status]').textContent='検証計画を取得中…'
    const query=new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,limit:'25'})
    if(token)query.set('cursor',token)
    try{
      const response=await request('/api/v1/verification-plan?'+query,{
        signal:active.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'取得できませんでした')
      if(active.signal.aborted)return
      if(result.snapshotId!==snapshot.snapshotId)throw Error('版が変わりました。再読み込みしてください。')
      const data=result.data
      $('[role=status]').textContent='受入条件 '+data.total+' · 分母 '+data.denominator+' 観点セル · '+
        Object.entries(data.assessmentCounts).map(([key,n])=>(labels[key]||key)+' '+n).join(' / ')
      const header=document.createElement('tr')
      for(const name of ['要求 / 受入条件',...data.viewpoints]){
        const th=document.createElement('th');th.textContent=name;header.append(th)
      }
      $('thead').append(header)
      for(const row of data.rows){
        const tr=document.createElement('tr'), first=document.createElement('td'), link=document.createElement('button')
        link.textContent=row.requirementId+' / '+row.acceptanceId
        link.onclick=()=>{dialog.close();openRequirement(row.requirementId)}
        first.append(link);tr.append(first)
        for(const cell of row.cells){
          const td=document.createElement('td'), control=document.createElement('button')
          control.textContent=labels[cell.assessmentState]||cell.assessmentState
          control.setAttribute('aria-label',row.requirementId+' '+row.acceptanceId+' '+cell.viewpoint+' '+control.textContent)
          control.onclick=()=>{
            detailController?.abort()
            detailController=new AbortController()
            const detail=$('[data-detail]');detail.replaceChildren()
            const title=document.createElement('strong');title.textContent=row.requirementId+' / '+row.acceptanceId+' · '+cell.viewpoint
            detail.append(title)
            if(!cell.obligations.length){const p=document.createElement('p');p.textContent='登録義務なし';detail.append(p)}
            for(const ob of cell.obligations){
              const p=document.createElement('p')
              p.textContent=ob.id+' · '+ob.applicability+' · '+(ob.reviewed?'承認確認済み':'要確認')+' · '+ob.reason
              detail.append(p)
            }
            showAssessment(detail,{request,snapshot,row,cell,signal:detailController.signal,
              onSaved:()=>page(cursor)})
          }
          td.append(control);tr.append(td)
        }
        $('tbody').append(tr)
      }
      following=result.nextCursor;$('[data-next]').disabled=!following
    }catch(error){if(!active.signal.aborted)$('[role=status]').textContent=error.message}
  }
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{controller?.abort();detailController?.abort()}
  $('[data-prev]').onclick=()=>{if(history.length)page(history.pop())}
  $('[data-next]').onclick=()=>{if(following){history.push(cursor);page(following)}}
  button.onclick=()=>{history=[];dialog.showModal();page(null)}
}

async function showAssessment(parent,{request,snapshot,row,cell,signal,onSaved}){
  const section=document.createElement('section'), status=document.createElement('p')
  status.setAttribute('role','status');status.textContent='適用判定を取得中…'
  section.append(status);parent.append(section)
  const key={requirementId:row.requirementId,acceptanceId:row.acceptanceId,viewpoint:cell.viewpoint}
  async function read(){
    const query=new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,
      requirement:key.requirementId,acceptance:key.acceptanceId,viewpoint:key.viewpoint})
    const response=await request('/api/v1/plan-assessment?'+query,{
      signal,headers:{'X-SAEL-Session':snapshot.session||''}})
    const result=await response.json()
    if(!response.ok)throw Error(result.message||'判定を取得できません')
    return result.data
  }
  try{
    const data=await read()
    if(signal.aborted)return
    const a=data.assessment
    status.textContent=a?'台帳 '+a.status+' · '+a.decision+' · '+a.reason+
      (a.reviewer?' · 確認者 '+a.reviewer:''):'独立した適用判定は未登録です。'
    const form=document.createElement('form')
    form.innerHTML='<p>判定者名はローカルの自己申告です。原文を確認して記録してください。</p>'+
      '<label>判定 <select data-decision><option value="undecided">未決</option>'+
      '<option value="applicable">適用</option><option value="NA">対象外</option></select></label>'+
      '<label>判定者 <input type="text" data-actor maxlength="100" required></label>'+
      '<label>理由 <input type="text" data-reason maxlength="2000" required></label>'+
      '<fieldset><legend>根拠アンカー</legend></fieldset><button type="submit">判定候補を保存</button>'
    const q=s=>form.querySelector(s)
    if(a)q('[data-decision]').value=a.decision
    for(const ref of data.sourceAnchorRefs){
      const label=document.createElement('label'), input=document.createElement('input')
      input.type='checkbox';input.value=ref;input.checked=!!a?.sourceAnchorRefs?.includes(ref)
      label.append(input,document.createTextNode(ref));q('fieldset').append(label)
    }
    const send=async(action,decision,actor,reason,refs)=>{
      const body={snapshotId:snapshot.snapshotId,...key,revision:data.revision,action,decision,actor,reason}
      if(action==='draft')body.sourceAnchorRefs=refs
      const response=await request('/api/v1/plan-assessment',{method:'POST',signal,
        headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify(body)})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'保存できません')
      if(!signal.aborted)onSaved()
    }
    const run=async fn=>{
      try{await fn()}catch(error){if(!signal.aborted)status.textContent=error.message+'。再選択して読み直してください。'}
    }
    form.onsubmit=e=>{
      e.preventDefault()
      const refs=[...form.querySelectorAll('input[type=checkbox]:checked')].map(n=>n.value)
      run(()=>send('draft',q('[data-decision]').value,q('[data-actor]').value,q('[data-reason]').value,refs))
    }
    section.append(form)
    if(a?.status==='draft'){
      const review=document.createElement('form')
      review.innerHTML='<p>独立レビュー</p><label>確認者 <input type="text" required maxlength="100"></label>'+
        '<label>理由 <input type="text" required maxlength="2000"></label>'+
        '<button type="submit" value="approved">承認</button><button type="submit" value="rejected">却下</button>'
      review.onsubmit=e=>{
        e.preventDefault()
        const [actor,reason]=review.querySelectorAll('input')
        run(()=>send('review',e.submitter.value,actor.value,reason.value))
      }
      section.append(review)
    }
  }catch(error){if(!signal.aborted)status.textContent=error.message}
}
