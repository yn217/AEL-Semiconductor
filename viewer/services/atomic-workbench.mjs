import {coalesceFrame} from '../rendering/coalesce-frame.mjs'
export function setupAtomicWorkbench(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','原子要求レビュー')
  dialog.innerHTML='<header><strong>原子要求レビュー</strong><button data-close>閉じる</button></header>'+
    '<label>分解 run <select data-run></select></label> <label>指摘 <select data-filter>'+
    '<option value="">すべて</option><option value="UNMAPPED_SOURCE">未対応原文</option>'+
    '<option value="DUPLICATE_OBLIGATION">重複</option><option value="SEMANTIC_">意味変更</option>'+
    '<option value="NO_EVIDENCE">根拠なし</option></select></label>'+
    '<p role="status" data-status></p><div data-canvas style="position:relative;display:grid;grid-template-columns:1fr 1fr;gap:1rem">'+
    '<section><h3>原文</h3><div data-source style="white-space:pre-wrap"></div></section>'+
    '<section><h3>原子要求</h3><div data-drafts></div><pre data-detail></pre></section>'+
    '<svg data-links aria-hidden="true" style="position:absolute;inset:0;width:100%;height:100%;overflow:visible;pointer-events:none"></svg></div>'+
    '<details><summary>関係義務・構造検査</summary><pre data-findings></pre></details>'+
    '<details><summary>分割・統合・条件訂正</summary><p>子義務と関係を編集し、差分を確認して新しい run を保存します。</p>'+
    '<textarea data-editor rows="12" style="width:100%"></textarea>'+
    '<button data-preview>差分を確認</button> <button data-save disabled>新しい run を保存</button>'+
    '<pre data-diff></pre></details>'+
    '<label>レビュー担当 <input data-actor></label> <label>理由 <input data-note></label> '+
    '<button data-decision="APPROVED">承認</button> <button data-decision="HELD">保留</button> '+
    '<button data-decision="REJECTED">却下</button>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  let review=null,selected=null,active=null,previewDigest=null,previewText=null,previewRevision=0
  function drawLinks(){
    const canvas=$('[data-canvas]'), svg=$('[data-links]');svg.replaceChildren()
    if(!dialog.open)return
    const target=$('[data-drafts] [aria-pressed="true"]')
    if(!target)return
    const base=canvas.getBoundingClientRect(), end=target.getBoundingClientRect()
    for(const mark of dialog.querySelectorAll('[data-source] mark')){
      const start=mark.getBoundingClientRect()
      const x1=start.right-base.left,y1=start.top+start.height/2-base.top
      const x2=end.left-base.left,y2=end.top+end.height/2-base.top,mid=(x1+x2)/2
      const path=document.createElementNS('http://www.w3.org/2000/svg','path')
      path.setAttribute('d','M '+x1+' '+y1+' C '+mid+' '+y1+' '+mid+' '+y2+' '+x2+' '+y2)
      path.setAttribute('fill','none');path.setAttribute('stroke','#38a6d8')
      path.setAttribute('stroke-width','1.6');path.setAttribute('opacity','.8');svg.append(path)
    }
  }
  const scheduleLinks=coalesceFrame(drawLinks)
  new ResizeObserver(scheduleLinks).observe($('[data-canvas]'))
  function render(){
    if(!review)return
    const draft=review.drafts.find(d=>d.draftId===selected)
    $('[data-detail]').textContent=draft?JSON.stringify(draft,null,2):''
    $('[data-source]').replaceChildren()
    for(const source of review.group?.sources||[]){
      const title=document.createElement('strong');title.textContent=source.occurrenceId+' '+source.locatorRef
      const text=document.createElement('div'), evidence=(draft?.sourceEvidence||[draft]).find(e=>e?.occurrenceId===source.occurrenceId)
      const quote=evidence?.quote
      const at=quote?(Number.isInteger(evidence.startChar)?evidence.startChar-source.start:source.text.indexOf(quote)):-1
      if(at<0||source.text.slice(at,at+quote.length)!==quote)text.textContent=source.text
      else{
        const mark=document.createElement('mark');mark.textContent=quote
        const linked=review.drafts.filter(d=>(d.sourceEvidence||[d]).some(e=>
          e.occurrenceId===source.occurrenceId&&e.quote===quote))
        if(linked.length>1){
          const cycle=()=>{const i=linked.findIndex(d=>d.draftId===selected)
            selected=linked[(i+1)%linked.length].draftId;render()}
          mark.tabIndex=0;mark.setAttribute('role','button');mark.title='関連する原子要求を切り替え'
          mark.onclick=cycle;mark.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();cycle()}}
        }
        text.append(source.text.slice(0,at),mark,source.text.slice(at+quote.length))
      }
      $('[data-source]').append(title,text)
    }
    $('[data-drafts]').replaceChildren()
    const filter=$('[data-filter]').value
    const matching=new Set(review.findings.filter(f=>f.code.startsWith(filter)).map(f=>f.id))
    for(const d of review.drafts){
      if(filter&&!matching.has(d.draftId)&&!matching.has(review.groupId))continue
      const b=document.createElement('button');b.textContent=d.draftId+' · '+d.currentReview.state
      b.setAttribute('aria-pressed',String(d.draftId===selected))
      b.onclick=()=>{selected=d.draftId;render()};$('[data-drafts]').append(b)
    }
    $('[data-findings]').textContent=JSON.stringify({findings:review.findings,relations:review.group?.relations,
      edges:review.group?.edges,transactions:review.group?.transactions},null,2)
    for(const b of dialog.querySelectorAll('[data-decision]'))
      b.disabled=!selected||!review.current||(b.dataset.decision==='APPROVED'&&review.findings.length>0)
    $('[data-preview]').disabled=!review.current
    scheduleLinks()
  }
  async function load(run){
    previewRevision++
    previewDigest=null;$('[data-save]').disabled=true
    active?.abort();const controller=active=new AbortController()
    const params=new URLSearchParams({snapshot:snapshot.snapshotId})
    if(run)params.set('run',run)
    $('[data-status]').textContent='取得中…'
    try{
      const res=await request('/api/v1/atomic-workbench?'+params,{signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session||''}})
      const body=await res.json()
      if(controller.signal.aborted||active!==controller)return
      if(!res.ok)throw Error(body.message||'取得できません')
      const data=body.data, select=$('[data-run]');select.replaceChildren()
      for(const r of data.runs)select.append(new Option(r.groupId+' / '+r.runId,r.runId))
      if(!run&&select.value){load(select.value);return}
      select.value=String(run||'');review=data.review||null
      selected=review?.drafts[0]?.draftId||null
      previewDigest=null;previewText=null;$('[data-save]').disabled=true;$('[data-diff]').textContent=''
      if(review?.group){
        const changes={scope:review.drafts[0]?.scope||{},children:review.drafts.map(d=>{
          const {currentReview,reviewState,groupId,scope,...child}=d;return child
        })}
        for(const k of ['relations','edges','transactions','requiredRelations','originalObligations',
          'decomposedObligations','assumptions'])if(k in review.group)changes[k]=review.group[k]
        $('[data-editor]').value=JSON.stringify(changes,null,2)
      }
      $('[data-status]').textContent=review?('指摘 '+review.findings.length+' · '+(review.current?'現行':'旧版')):'分解 run が未登録です。'
      if(review)render()
      else{for(const s of ['[data-source]','[data-drafts]','[data-detail]','[data-findings]'])$(s).replaceChildren()
        for(const b of dialog.querySelectorAll('[data-decision]'))b.disabled=true}
    }catch(e){if(!controller.signal.aborted)$('[data-status]').textContent=e.message}
  }
  $('[data-run]').onchange=()=>load($('[data-run]').value)
  $('[data-filter]').onchange=render
  $('[data-editor]').oninput=()=>{previewRevision++;previewDigest=null;$('[data-save]').disabled=true}
  async function revise(save){
    const actor=$('[data-actor]').value.trim(),raw=$('[data-editor]').value
    if(!actor){$('[data-status]').textContent='レビュー担当を入力してください。';return}
    if(save&&(!previewDigest||previewText!==raw))return
    const revision=++previewRevision
    if(!save){previewDigest=null;$('[data-save]').disabled=true}
    if(save)$('[data-save]').disabled=true
    try{
      const changes=JSON.parse(raw)
      const res=await request('/api/v1/atomic-revise',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshot:snapshot.snapshotId,run:review.runId,changes,actor,
          previewDigest:save?previewDigest:null})})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'変更を処理できません')
      if(save){load(body.data.runId);return}
      if(revision!==previewRevision||raw!==$('[data-editor]').value)return
      previewDigest=body.data.previewDigest;previewText=raw
      $('[data-diff]').textContent=JSON.stringify({diff:body.data.diff,findings:body.data.findings},null,2)
      $('[data-save]').disabled=false
    }catch(e){if(revision===previewRevision){
      $('[data-diff]').textContent=e.message
      if(save&&previewDigest&&previewText===$('[data-editor]').value)$('[data-save]').disabled=false
    }}
  }
  $('[data-preview]').onclick=()=>revise(false)
  $('[data-save]').onclick=()=>revise(true)
  for(const b of dialog.querySelectorAll('[data-decision]'))b.onclick=async()=>{
    const actor=$('[data-actor]').value.trim(),note=$('[data-note]').value.trim()
    if(!actor||!note){$('[data-status]').textContent='担当と理由を入力してください。';return}
    try{
      const res=await request('/api/v1/atomic-review',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshot:snapshot.snapshotId,run:review.runId,draft:selected,
          decision:b.dataset.decision,actor,note})})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'保存できません')
      load(review.runId)
    }catch(e){$('[data-status]').textContent=e.message}
  }
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>active?.abort()
  button.onclick=()=>{dialog.showModal();load(null)}
}
