// Renders the Core judgement of /api/v1/reference-scoreboard. No judgement here: unknown stays 未判定.
const UNJUDGED='未判定'
const INDEPENDENCE={risk:'同一誤りリスクあり',no_recorded_dependency:'依存の記録なし（要レビュー）'}
const EVIDENCE={current:'current',stale:'stale（旧モデル版）',excluded:'対象外'}

export function renderReferenceScoreboard(host,payload,context){
  host.replaceChildren()
  if(!payload||!payload.independence||!Array.isArray(payload.evidence)){
    const none=document.createElement('p');none.dataset.status='missing';none.textContent=UNJUDGED;host.append(none);return
  }
  const stale=payload.snapshotId!==context.snapshot||payload.profileId!==context.profile
  host.dataset.state=stale?'stale':'current'
  const head=document.createElement('p');head.dataset.role='status'
  head.textContent=stale?'版またはprofileが現在と異なります（古い結果）':`${payload.snapshotId} / ${payload.profileId}`
  host.append(head)
  const ind=document.createElement('p');ind.dataset.role='independence'
  const text=INDEPENDENCE[payload.independence.status]
  ind.dataset.value=text===undefined?'unknown':payload.independence.status
  ind.dataset.state=stale?'stale':text===undefined?'unknown':'known'
  ind.textContent=`${text===undefined?UNJUDGED:text}: ${(payload.independence.reasons||[]).join(' / ')}`
  host.append(ind)
  const run=document.createElement('p');run.dataset.role='runner'
  run.dataset.value=payload.runner&&payload.runner.allowed===true?'allowed':'denied'
  run.textContent=run.dataset.value==='allowed'?'自動実行: 許可':`自動実行: 不可 (${payload.runner?.reason??''})`
  host.append(run)
  const el=document.createElement('table');el.dataset.role='evidence'
  const tr0=el.createTHead().insertRow()
  for(const c of ['id','state','reason']){const th=document.createElement('th');th.textContent=c;tr0.append(th)}
  const body=el.createTBody()
  for(const ev of payload.evidence){
    const tr=body.insertRow();tr.dataset.id=ev.id
    const label=EVIDENCE[ev.state]
    const cells={id:ev.id,state:label===undefined?UNJUDGED:label,reason:ev.reason}
    for(const [field,value] of Object.entries(cells)){
      const td=tr.insertCell();td.dataset.field=field;td.textContent=value
      td.dataset.state=stale||ev.state==='stale'?'stale':label===undefined?'unknown':'known'
    }
  }
  host.append(el)
  const matching=payload.matching
  const heading=document.createElement('h4');heading.textContent='Transaction 照合';host.append(heading)
  const details=document.createElement('pre')
  details.dataset.role='matching'
  details.textContent=matching?.status==='evaluated'
    ? JSON.stringify({results:matching.results,pending:matching.pending},null,2)
    : '未判定 · '+(matching?.reason||'証跡なし')
  host.append(details)
}

export function setupReferenceScoreboard(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','参照モデル独立性')
  dialog.innerHTML='<header><strong>参照モデル独立性</strong><button data-close>閉じる</button></header>'+
    '<p>同一誤りリスクと旧証跡を表示します。根拠の無い判定は未判定です。モデルは実行しません。</p>'+
    '<label>model JSON <textarea data-model rows="3" cols="60">{}</textarea></label> '+
    '<label>rtlDigests JSON <textarea data-rtl rows="2" cols="60">[]</textarea></label> '+
    '<label>evidence JSON <textarea data-evidence rows="4" cols="60">[]</textarea></label> '+
    '<button data-load>表示</button><p role="status" data-status></p><div data-host></div>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  let active=null
  async function load(){
    active?.abort()
    const controller=new AbortController();active=controller
    const query=new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,
      model:$('[data-model]').value,rtlDigests:$('[data-rtl]').value,evidence:$('[data-evidence]').value})
    $('[data-status]').textContent='取得中…'
    try{
      const response=await request('/api/v1/reference-scoreboard?'+query,{signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'取得できませんでした')
      if(controller.signal.aborted)return
      $('[data-status]').textContent=''
      renderReferenceScoreboard($('[data-host]'),result.data,{snapshot:snapshot.snapshotId,profile:snapshot.profileId})
    }catch(error){
      if(!controller.signal.aborted){$('[data-status]').textContent=error.message;$('[data-host]').replaceChildren()}
    }
  }
  $('[data-load]').onclick=load
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{active?.abort();active=null}
  button.onclick=()=>{dialog.showModal();load()}
}
