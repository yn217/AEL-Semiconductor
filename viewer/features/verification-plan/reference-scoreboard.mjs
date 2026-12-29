// Renders the Core judgement of /api/v1/reference-scoreboard. No judgement here: unknown stays 未判定.
import {mountComparisonLayout} from '../workflow/comparison-layout.mjs'
const UNJUDGED='未判定'
const INDEPENDENCE={risk:'同一誤りリスクあり',no_recorded_dependency:'依存の記録なし（要レビュー）'}
const EVIDENCE={current:'current',stale:'stale（旧モデル版）',excluded:'対象外'}

export function renderReferenceLinks(host,graph,{openAnchor}={}){
  const section=document.createElement('section')
  const title=document.createElement('h4');title.textContent='原文・コード・証跡の相互参照'
  section.append(title)
  const entries=new Map((graph?.entries||[]).map(entry=>[entry.id,entry]))
  const detail=document.createElement('div'), back=document.createElement('button')
  back.type='button';back.textContent='前の参照に戻る'
  let selected=null, history=[], split='horizontal', visiblePanes=[]
  const buttons=new Map()
  function show(id,record=true,position=null){
    const entry=entries.get(id)
    if(!entry)return
    if(record&&selected!==null&&selected!==id)
      history.push({id:selected,scroll:visiblePanes.map(p=>[p.scrollTop,p.scrollLeft])})
    selected=id
    detail.replaceChildren()
    const heading=document.createElement('p')
    heading.tabIndex=-1
    heading.textContent=entry.kind+' · '+entry.id+' · '+entry.label
    const panes=document.createElement('div'), current=document.createElement('section'), related=document.createElement('section')
    current.setAttribute('aria-label','選択した参照')
    related.setAttribute('aria-label','関連する参照')
    current.append(heading)
    if(openAnchor&&['source','code'].includes(entry.kind)){
      const open=document.createElement('button'), status=document.createElement('p')
      open.type='button';open.textContent='登録された原文アンカーを開く'
      status.setAttribute('role','status')
      open.onclick=async()=>{
        open.disabled=true
        try{
          if(!await openAnchor(entry.id))status.textContent='登録済みアンカーを解決できません。'
        }catch{status.textContent='原文アンカーを取得できません。'}
        finally{open.disabled=false}
      }
      current.append(open,status)
    }
    for(const link of entry.links||[]){
      const button=document.createElement('button');button.type='button'
      const target=entries.get(link)
      button.textContent=target?target.kind+' · '+link+' · '+target.label:'関連 '+link
      button.onclick=()=>show(link)
      related.append(button)
    }
    panes.append(current,related);detail.append(panes)
  mountComparisonLayout(document,panes,[current,related],{layoutKey:'reference-scoreboard',initial:split,onChange:value=>{split=value}})
    visiblePanes=[current,related]
    if(position)visiblePanes.forEach((pane,i)=>{
      if(position[i]){pane.scrollTop=position[i][0];pane.scrollLeft=position[i][1]}
    })
    for(const [key,button] of buttons){
      if(key===id)button.setAttribute('aria-current','true')
      else button.removeAttribute('aria-current')
    }
    back.disabled=!history.length
    heading.focus({preventScroll:true})
  }
  back.disabled=true
  back.onclick=()=>{if(history.length){const previous=history.pop();show(previous.id,false,previous.scroll)}}
  section.append(back)
  for(const entry of entries.values()){
    const button=document.createElement('button');button.type='button'
    button.textContent=entry.kind+' · '+entry.id
    button.onclick=()=>show(entry.id)
    buttons.set(entry.id,button);section.append(button)
  }
  if(!entries.size){
    const empty=document.createElement('p');empty.textContent='参照は未登録です。';section.append(empty)
  }
  if(graph?.dangling?.length||graph?.excluded?.length){
    const warning=document.createElement('p')
    warning.textContent='未解決参照 '+(graph.dangling?.length||0)+' 件 · 版/profile対象外 '+(graph.excluded?.length||0)+' 件'
    section.append(warning)
  }
  section.append(detail);host.append(section)
}

export function renderReferenceScoreboard(host,payload,context,options={}){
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
  if(!stale)renderReferenceLinks(host,payload.references,options)
  const matching=payload.matching
  const heading=document.createElement('h4');heading.textContent='Transaction 照合';host.append(heading)
  const details=document.createElement('pre')
  details.dataset.role='matching'
  details.textContent=matching?.status==='evaluated'
    ? JSON.stringify({results:matching.results,pending:matching.pending},null,2)
    : '未判定 · '+(matching?.reason||'証跡なし')
  host.append(details)
}

export function setupReferenceScoreboard(button,{request,snapshot,openAnchor}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','参照モデル独立性')
  dialog.innerHTML='<header><strong>参照モデル独立性</strong><button data-close>閉じる</button></header>'+
    '<p>同一誤りリスクと旧証跡を表示します。根拠の無い判定は未判定です。モデルは実行しません。</p>'+
    '<label>model JSON <textarea data-model rows="3" cols="60">{}</textarea></label> '+
    '<p>相互参照は model.referenceEntries に id、kind、refs、snapshotId、profileId を登録します。</p>'+
    '<label>rtlDigests JSON <textarea data-rtl rows="2" cols="60">[]</textarea></label> '+
    '<label>evidence JSON <textarea data-evidence rows="4" cols="60">[]</textarea></label> '+
    '<button data-load>入力候補を表示</button> <button data-registered>登録済み根拠を取得</button><p role="status" data-status></p><div data-host></div>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  let active=null
  async function load(registered=false){
    active?.abort()
    const controller=new AbortController();active=controller
    const query=new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId})
    if(!registered){
      query.set('model',$('[data-model]').value);query.set('rtlDigests',$('[data-rtl]').value)
      query.set('evidence',$('[data-evidence]').value)
    }
    $('[data-status]').textContent='取得中…'
    try{
      const response=await request('/api/v1/reference-scoreboard'+(registered?'/registered':'')+'?'+query,{signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'取得できませんでした')
      if(controller.signal.aborted)return
      if(result.snapshotId!==snapshot.snapshotId||result.profileId!==snapshot.profileId)throw Error('版が変更されました')
      $('[data-status]').textContent=registered&&result.data?.registration?.status!=='ok'?'登録済み根拠は未確認です。':''
      renderReferenceScoreboard($('[data-host]'),result.data,{snapshot:snapshot.snapshotId,profile:snapshot.profileId},
        {openAnchor:openAnchor?async id=>{
          const opened=await openAnchor(id)
          if(opened)dialog.close()
          return opened
        }:null})
    }catch(error){
      if(!controller.signal.aborted){$('[data-status]').textContent=error.message;$('[data-host]').replaceChildren()}
    }
  }
  $('[data-load]').onclick=()=>load(false)
  $('[data-registered]').onclick=()=>load(true)
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{active?.abort();active=null}
  button.onclick=()=>{dialog.showModal();load(true)}
}
