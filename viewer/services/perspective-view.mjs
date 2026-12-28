// A matching quotation is a location aid. Semantic support is a separate review.
export function extractionEvidenceCards(item){
  const evidence=Array.isArray(item?.result?.sourceEvidence)?item.result.sourceEvidence:[]
  return evidence.filter(e=>e&&typeof e==='object').map(e=>({
    quote:typeof e.quote==='string'?e.quote:'',
    occurrenceId:typeof e.occurrenceId==='string'?e.occurrenceId:null,
    locatorRef:typeof e.locatorRef==='string'?e.locatorRef:null,
    revisionId:typeof e.revisionId==='string'?e.revisionId:null
  }))
}
export function setupPerspectiveView(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','原文×抽出観点')
  dialog.innerHTML='<header><strong>原文×抽出観点</strong><button data-close>閉じる</button></header>'+
    '<p>処理義務を表示します。処理済みでも要求抽出の完全性は保証されません。</p>'+
    '<label>対象範囲 <select data-scope></select></label> '+
    '<label>観点 <select data-perspective><option value="">すべて</option></select></label> '+
    '<label>章 <select data-chapter><option value="">すべて</option></select></label> '+
    '<label>IP <select data-ip><option value="">すべて</option></select></label> '+
    '<label>表示 <select data-mode><option value="processing">処理</option><option value="review">レビュー</option></select></label> '+
    '<label><input type="checkbox" data-source-first> 原文を先に確認する</label> '+
    '<label>状態 <select data-state></select></label>'+
    '<p role="status" data-status></p><div data-summary aria-label="観点別の残件"></div><div class="decision-scroll"><table><thead></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav>'+
    '<section data-detail tabindex="0" aria-label="選択した処理義務"><p>セルを選択すると質問と証跡を表示します。</p></section>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  let scope=null,offset=0,next=null,active=null
  function options(select,values,all=true){
    const selected=select.value;select.replaceChildren()
    if(all)select.append(new Option('すべて',''))
    for(const [id,label] of values)select.append(new Option(label,id))
    select.value=[...select.options].some(o=>o.value===selected)?selected:''
  }
  function stateOptions(){
    const values=$('[data-mode]').value==='review'
      ?['PENDING','APPROVED','REJECTED'].map(s=>['REVIEW_'+s,s])
      :['UNPROCESSED','EXTRACTED','NO_REQUIREMENT','NOT_APPLICABLE','UNCERTAIN','CONFLICT'].map(s=>[s,s])
    options($('[data-state]'),values)
  }
  stateOptions()
  async function load(){
    active?.abort()
    const controller=active=new AbortController()
    const params=new URLSearchParams({snapshot:snapshot.snapshotId,offset:String(offset),limit:'60'})
    if(scope)params.set('scope',scope)
    if($('[data-perspective]').value)params.set('perspective',$('[data-perspective]').value)
    for(const key of ['chapter','ip','state']){
      const value=$('[data-'+key+']').value
      if(value)params.set(key,value)
    }
    $('[data-status]').textContent='取得中…'
    $('thead').replaceChildren();$('tbody').replaceChildren()
    $('[data-detail]').textContent='セルを選択すると質問と証跡を表示します。'
    $('[data-prev]').disabled=!offset;$('[data-next]').disabled=true
    try{
      const response=await request('/api/v1/perspective-workbench?'+params,{
        signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const body=await response.json()
      if(!response.ok)throw Error(body.message||'取得できません')
      if(controller.signal.aborted)return
      if(body.snapshotId!==snapshot.snapshotId)throw Error('表示版が変更されました')
      const data=body.data
      if(!scope){
        const select=$('[data-scope]');select.replaceChildren()
        for(const item of data.scopes){
          const option=document.createElement('option')
          option.value=item.scopeId;option.textContent=item.scopeId;select.append(option)
        }
        scope=select.value||null
        if(scope){load();return}
        $('[data-status]').textContent='原文カバレッジ範囲が未登録です。';return
      }
      const filter=$('[data-perspective]'), chosen=filter.value
      filter.replaceChildren(new Option('すべて',''))
      for(const p of data.perspectives)filter.append(new Option(p.id+' '+p.name,p.id))
      filter.value=chosen
      options($('[data-chapter]'),data.facets.chapters.map(x=>[x,x]))
      options($('[data-ip]'),data.facets.ips.map(x=>[x,x]))
      const overview=$('[data-summary]');overview.replaceChildren()
      for(const p of data.perspectives){
        const counts=data.summary?.perPerspective?.[p.id]
        const control=document.createElement('button');control.type='button'
        control.textContent=p.id+' · 未処理 '+(counts?.unprocessed??'未集計')+
          (counts?.conflict?' · 競合 '+counts.conflict:'')
        control.title=p.name;control.setAttribute('aria-pressed',String(chosen===p.id))
        control.onclick=()=>{filter.value=p.id;offset=0;load()}
        overview.append(control)
      }
      const columns=chosen?data.perspectives.filter(p=>p.id===chosen):data.perspectives
      const head=document.createElement('tr')
      for(const label of ['原文',...columns.map(p=>p.id+' '+p.name)]){
        const cell=document.createElement('th');cell.textContent=label;head.append(cell)
      }
      $('thead').append(head)
      const rows=new Map()
      for(const item of data.items){
        if(!rows.has(item.occurrenceId)){
          const tr=document.createElement('tr'), label=document.createElement('th')
          label.textContent=item.occurrenceId;tr.append(label)
          const cells=new Map()
          for(const p of columns){const td=document.createElement('td');tr.append(td);cells.set(p.id,td)}
          rows.set(item.occurrenceId,cells);$('tbody').append(tr)
        }
        const cell=rows.get(item.occurrenceId).get(item.perspectiveId)
        const action=document.createElement('button')
        action.textContent=$('[data-source-first]').checked?'原文を確認':(item.result?($('[data-mode]').value==='review'?item.result.reviewState:
          item.result.disposition)+' · '+item.result.reviewState:'未処理')+(item.queued?' · 再投入待ち':'')
        action.onclick=()=>{
          const detail=$('[data-detail]');detail.replaceChildren()
          const openSource=reference=>{
            const target=document.getElementById('source-map-open')
            if(!target||!reference)return
            target.dataset.mapScope=scope;target.dataset.mapReference=reference
            dialog.close();target.click()
          }
          const source=document.createElement('button')
          source.textContent='原文マップへ · '+item.occurrenceId
          source.onclick=()=>openSource(item.occurrenceId)
          detail.append(source)
          const results=document.createElement('section')
          if($('[data-source-first]').checked){
            const reveal=document.createElement('button')
            reveal.textContent='抽出結果と根拠を表示'
            results.hidden=true
            reveal.onclick=()=>{results.hidden=false;reveal.hidden=true}
            detail.append(reveal)
          }
          detail.append(results)
          for(const [title,value] of [
            ['原文',item.sourceId+' · '+item.occurrenceId+'\n'+JSON.stringify(item.locator??null)],
            ['質問',item.question],
            ['要求候補 ID',item.result?.requirementRefs?.length?item.result.requirementRefs.join(' · '):'要求候補未登録'],
            ['回答',item.result?JSON.stringify(item.result,null,2):'処理結果未登録']
          ]){
            const heading=document.createElement('h3'), body=document.createElement('pre')
            heading.textContent=title;body.textContent=value;results.append(heading,body)
          }
          const evidenceHeading=document.createElement('h3')
          evidenceHeading.textContent='要求の原文根拠';results.append(evidenceHeading)
          const evidence=extractionEvidenceCards(item)
          if(!evidence.length){const missing=document.createElement('p');missing.textContent='根拠未登録';results.append(missing)}
          for(const e of evidence){
            const card=document.createElement('section'), quote=document.createElement('blockquote'), meta=document.createElement('p')
            quote.textContent=e.quote||'引用文未登録'
            meta.textContent='位置 '+(e.locatorRef??'未登録')+' · 版 '+(e.revisionId??'不明')+
              ' · 引用一致と意味的支持は別途確認'
            card.append(quote,meta)
            if(e.occurrenceId){
              const jump=document.createElement('button');jump.textContent='根拠原文へ · '+e.occurrenceId
              jump.onclick=()=>openSource(e.occurrenceId);card.append(jump)
            }
            results.append(card)
          }
          const jump=document.createElement('button');jump.textContent='原文マップへ'
          jump.onclick=()=>openSource(item.occurrenceId)
          results.append(jump)
          const form=document.createElement('form')
          const actor=document.createElement('input'), reason=document.createElement('input')
          actor.placeholder='確認者';actor.required=true;actor.maxLength=500
          reason.placeholder='再投入理由';reason.required=true;reason.maxLength=500
          const submit=document.createElement('button'), status=document.createElement('span')
          submit.type='submit';submit.textContent=item.queued?'再投入待ち':'再投入を登録';submit.disabled=item.queued
          form.append(actor,reason,submit,status);results.append(form)
          form.onsubmit=async event=>{
            event.preventDefault();submit.disabled=true
            try{
              const response=await request('/api/v1/perspective-requeue',{method:'POST',
                headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
                body:JSON.stringify({snapshot:snapshot.snapshotId,scope,generation:data.generation,
                  occurrence:item.occurrenceId,perspective:item.perspectiveId,actor:actor.value.trim(),reason:reason.value.trim()})})
              const body=await response.json()
              if(!response.ok)throw Error(body.message||'登録できません')
              status.textContent='再投入待ちを登録しました。AIタスク計画の再生成時に反映されます。'
              item.queued=true;submit.textContent='再投入待ち'
            }catch(error){status.textContent=error.message;submit.disabled=false}
          }
        }
        cell.append(action)
      }
      next=data.nextOffset
      $('[data-status]').textContent='全体分母 '+data.overallExpected+' · 絞り込み分母 '+data.filteredExpected+
        ' · 状態該当 '+data.total+
        (data.summary?' · 処理 '+data.summary.processed+' · 承認 '+data.summary.approved:' · 結果未登録')+
        (data.provisional?' · 分母暫定':'')+' · ライブラリ '+data.libraryDigest.slice(0,12)
      $('[data-page]').textContent=data.total?(offset+1)+'–'+Math.min(offset+60,data.total):'0 件'
      $('[data-next]').disabled=next==null
    }catch(error){if(!controller.signal.aborted)$('[data-status]').textContent=error.message}
  }
  $('[data-scope]').onchange=()=>{
    scope=$('[data-scope]').value;offset=0
    for(const key of ['perspective','chapter','ip','state'])$('[data-'+key+']').value=''
    load()
  }
  $('[data-perspective]').onchange=()=>{offset=0;load()}
  for(const key of ['chapter','ip','state'])$('[data-'+key+']').onchange=()=>{offset=0;load()}
  $('[data-mode]').onchange=()=>{
    $('[data-state]').value='';stateOptions();offset=0;load()
  }
  $('[data-source-first]').onchange=()=>{offset=0;load()}
  $('[data-prev]').onclick=()=>{offset=Math.max(0,offset-60);load()}
  $('[data-next]').onclick=()=>{if(next!=null){offset=next;load()}}
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>active?.abort()
  button.onclick=()=>{dialog.showModal();load()}
}
