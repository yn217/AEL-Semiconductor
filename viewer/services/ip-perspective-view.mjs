export function setupIpPerspectiveView(button,{request,snapshot,onComparison=()=>{},clearComparison=()=>{}}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','IP別抽出観点')
  dialog.innerHTML='<header><strong>IP別抽出観点</strong><button data-close>閉じる</button></header>'+
    '<button data-compare>両IPの契約候補を比較</button>'+
    '<label>原文範囲 <select data-coverage></select></label> '+
    '<label>IP階層 <select data-ip><option value="">すべて</option></select></label> '+
    '<label>共通・IP Pack <select data-pack><option value="">すべて</option></select></label>'+
    '<p role="status" data-status></p><button data-issues>帰属・対象外の詳細</button>'+
    '<section data-issue-panel hidden><h3>未帰属原文</h3><div data-unassigned></div>'+
    '<nav><button data-unassigned-prev>前へ</button><span data-unassigned-page></span><button data-unassigned-next>次へ</button></nav>'+
    '<pre data-issue-detail></pre></section><div class="decision-scroll"><table><thead><tr>'+
    '<th>IP範囲</th><th>原文</th><th>Pack / 観点</th><th>適用状態</th></tr></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav>'+
    '<pre data-detail tabindex="0">行を選択すると質問と原文位置を表示します。</pre>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  $('[data-compare]').onclick=()=>{
    const compare=document.createElement('dialog');compare.className='decision-preview'
    compare.style.cssText='width:min(960px,94vw);max-height:90vh;overflow:auto'
    compare.innerHTML='<header><strong>両IPの契約候補比較</strong> <button data-close>閉じる</button></header>'+
      '<p>プロジェクト内の JSON 候補を指定します。宣言された版・プロファイル・インスタンス・domain を表示します。比較結果は承認を意味しません。</p>'+
      '<p><label>Producer JSON <input data-producer placeholder="contracts/producer.json"></label></p>'+
      '<p><label>Consumer JSON <input data-consumer placeholder="contracts/consumer.json"></label></p>'+
      '<button data-run>比較</button><p data-status role="status"></p><div data-cards style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(260px,100%),1fr));gap:.7rem"></div>'+
      '<div data-findings></div><details><summary>比較結果 JSON</summary><pre data-result style="white-space:pre-wrap;overflow-wrap:anywhere"></pre></details>'
    document.body.append(compare)
    const q=s=>compare.querySelector('[data-'+s+']')
    let controller=null
    function resetResult(){q('result').textContent='';q('cards').replaceChildren();q('findings').replaceChildren()}
    function renderResult(data){
      resetResult()
      const node=(tag,text)=>{const el=document.createElement(tag);el.textContent=text;return el}
      for(const [label,side] of [['Producer',data.producer],['Consumer',data.consumer]]){
        const other=side===data.producer?data.consumer:data.producer
        const card=document.createElement('section');card.className='detail-card'
        card.append(node('strong',label+' · '+side.endpointId))
        const list=document.createElement('dl')
        const fields=Object.fromEntries([...new Set([...Object.keys(side.fields),...Object.keys(other.fields)])].map(k=>[k,side.fields[k]]))
        for(const [key,value] of Object.entries({...side.identity,...fields,digest:side.digest})){
          const changed=Object.hasOwn(fields,key)&&JSON.stringify(value)!==JSON.stringify(other.fields[key])
          const term=node('dt',key+(changed?' · 差分':'')),valueNode=node('dd',value===undefined?'未記載':typeof value==='string'?value:JSON.stringify(value))
          if(changed)valueNode.style.color='var(--status-warning)'
          list.append(term,valueNode)
        }
        card.append(list);q('cards').append(card)
      }
      const table=document.createElement('table'),head=document.createElement('tr')
      for(const name of ['検査','結果','根拠'])head.append(node('th',name))
      table.append(head)
      for(const finding of data.findings){
        const row=document.createElement('tr')
        for(const value of [finding.check,finding.status,finding.reason])row.append(node('td',value))
        table.append(row)
      }
      q('findings').append(table);q('result').textContent=JSON.stringify(data,null,2)
    }
    q('close').onclick=()=>compare.close()
    compare.onclose=()=>{controller?.abort();clearComparison();compare.remove()}
    for(const key of ['producer','consumer'])q(key).oninput=()=>{controller?.abort();controller=null;clearComparison();resetResult();q('status').textContent=''}
    q('run').onclick=async()=>{
      controller?.abort();const active=controller=new AbortController()
      const params=new URLSearchParams({snapshot:snapshot.snapshotId,producer:q('producer').value.trim(),consumer:q('consumer').value.trim()})
      q('status').textContent='比較中…';resetResult()
      try{
        const response=await request('/api/v1/scoped-interface-compare?'+params,{signal:active.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
        if(response.status===401||response.status===403){window.dispatchEvent(new Event('sael:permission-revoked'));return}
        const body=await response.json()
        if(controller!==active||active.signal.aborted)return
        if(!response.ok)throw Error(body.message||'候補を比較できません')
        onComparison(body.data.producer.identity,body.data.consumer.identity)
        renderResult(body.data);q('status').textContent='候補比較 · 未承認'
      }catch(error){if(controller===active&&!active.signal.aborted)q('status').textContent=error.message}
    }
    compare.showModal()
  }
  let coverage=null,offset=0,next=null,active=null,details=null,unassignedOffset=0,unassignedNext=null
  function openSource(occurrence){
    const target=document.getElementById('source-map-open')
    if(!target)return
    target.dataset.mapScope=coverage;target.dataset.mapReference=occurrence
    dialog.close();target.click()
  }
  async function load(){
    active?.abort()
    const controller=active=new AbortController()
    const params=new URLSearchParams({snapshot:snapshot.snapshotId,offset:String(offset),limit:'50'})
    if(coverage)params.set('scope',coverage)
    if($('[data-ip]').value)params.set('ipScope',$('[data-ip]').value)
    if($('[data-pack]').value)params.set('pack',$('[data-pack]').value)
    if(unassignedOffset)params.set('unassignedOffset',String(unassignedOffset))
    $('[data-status]').textContent='取得中…'
    $('tbody').replaceChildren()
    $('[data-prev]').disabled=!offset;$('[data-next]').disabled=true
    try{
      const response=await request('/api/v1/ip-perspective-workbench?'+params,{
        signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const body=await response.json()
      if(!response.ok)throw Error(body.message||'IP観点を取得できません')
      const data=body.data
      if(!coverage){
        const select=$('[data-coverage]');select.replaceChildren()
        for(const s of data.scopes)select.append(new Option(s.scopeId,s.scopeId))
        coverage=select.value||null
        if(coverage){load();return}
        $('[data-status]').textContent='IP帰属 manifest または原文範囲が未登録です。';return
      }
      const select=$('[data-ip]'),chosen=select.value
      details={issues:data.issues,unassignedCount:data.unassignedCount,unassigned:data.unassigned,exclusions:data.exclusions}
      const missing=$('[data-unassigned]');missing.replaceChildren()
      for(const id of data.unassigned){
        const b=document.createElement('button');b.textContent=id+' · 原文へ';b.onclick=()=>openSource(id);missing.append(b)
      }
      unassignedNext=data.nextUnassignedOffset
      $('[data-unassigned-prev]').disabled=!unassignedOffset
      $('[data-unassigned-next]').disabled=unassignedNext==null
      $('[data-unassigned-page]').textContent=data.unassignedCount?String(unassignedOffset+1)+'–'+
        Math.min(unassignedOffset+50,data.unassignedCount)+' / '+data.unassignedCount:'0 件'
      $('[data-issue-detail]').textContent=JSON.stringify({issues:data.issues,exclusions:data.exclusions},null,2)
      select.replaceChildren(new Option('すべて',''))
      for(const s of data.scopes)select.append(new Option((s.parent?s.parent+' / ':'')+s.id+' · '+s.status,s.id))
      select.value=chosen
      const pack=$('[data-pack]'), selectedPack=pack.value
      pack.replaceChildren(new Option('すべて',''))
      for(const id of data.packs)pack.append(new Option(id==='COMMON'?'共通':id,id))
      pack.value=selectedPack
      for(const item of data.items){
        const tr=document.createElement('tr')
        for(const value of [item.scopeId,item.occurrenceId,item.packId+' / '+item.perspectiveId,
          item.result?item.result.disposition+' · '+item.result.reviewState:item.state+' · 未処理']){
          const td=document.createElement('td');td.textContent=value;tr.append(td)
        }
        tr.tabIndex=0
        const show=()=>{
          const detail=$('[data-detail]');detail.textContent=JSON.stringify(item,null,2)
          const jump=document.createElement('button');jump.textContent='原文マップへ'
          jump.onclick=()=>openSource(item.occurrenceId)
          detail.append(jump)
        }
        tr.onclick=show;tr.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();show()}}
        $('tbody').append(tr)
      }
      next=data.nextOffset
      $('[data-status]').textContent='全体義務 '+data.expected+' · 表示対象 '+data.total+
        (data.summary?' · 処理 '+data.summary.processed+' · 未承認 '+data.summary.unapproved+
          ' · 不確実 '+data.summary.uncertain+' · 矛盾 '+data.summary.conflict:'')+
        ' · 未帰属原文 '+data.unassignedCount+' · 帰属指摘 '+data.issues.length+
        ' · 対象外候補 '+data.exclusions.length
      $('[data-page]').textContent=data.total?(offset+1)+'–'+Math.min(offset+50,data.total):'0 件'
      $('[data-next]').disabled=next==null
    }catch(error){if(!controller.signal.aborted)$('[data-status]').textContent=error.message}
  }
  $('[data-coverage]').onchange=()=>{coverage=$('[data-coverage]').value;offset=0;unassignedOffset=0;$('[data-ip]').value='';$('[data-pack]').value='';load()}
  $('[data-ip]').onchange=()=>{offset=0;load()}
  $('[data-pack]').onchange=()=>{offset=0;load()}
  $('[data-issues]').onclick=()=>{$('[data-issue-panel]').hidden=!$('[data-issue-panel]').hidden}
  $('[data-unassigned-prev]').onclick=()=>{unassignedOffset=Math.max(0,unassignedOffset-50);load()}
  $('[data-unassigned-next]').onclick=()=>{if(unassignedNext!=null){unassignedOffset=unassignedNext;load()}}
  $('[data-prev]').onclick=()=>{offset=Math.max(0,offset-50);load()}
  $('[data-next]').onclick=()=>{if(next!=null){offset=next;load()}}
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>active?.abort()
  button.onclick=()=>{coverage=null;offset=0;unassignedOffset=0;$('[data-issue-panel]').hidden=true;$('[data-ip]').value='';$('[data-pack]').value='';dialog.showModal();load()}
}
