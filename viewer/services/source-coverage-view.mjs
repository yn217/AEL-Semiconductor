export function setupSourceCoverage(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','原文カバレッジ')
  dialog.innerHTML='<header><strong>原文カバレッジ</strong><button data-close>閉じる</button></header>'+
    '<p>原文の処理・判断・レビューを別々に集計します。意味的網羅性は未判定です。</p>'+
    '<label>対象範囲 <select data-scope></select></label><p role="status" data-status></p>'+
    '<div class="decision-scroll"><table><thead><tr><th>原文ID</th><th>未処理区分</th><th>詳細</th><th>原文</th></tr></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  let scope=null,offset=0,next=null,active=null
  async function load(){
    active?.abort()
    const controller=active=new AbortController()
    const params=new URLSearchParams({snapshot:snapshot.snapshotId,offset:String(offset),limit:'100'})
    if(scope)params.set('scope',scope)
    $('[data-status]').textContent='取得中…'
    $('tbody').replaceChildren()
    $('[data-prev]').disabled=offset===0
    $('[data-next]').disabled=true
    try{
      const response=await request('/api/v1/source-coverage?'+params,{
        signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'集計を取得できません')
      if(controller.signal.aborted)return
      if(result.snapshotId!==snapshot.snapshotId)throw Error('表示版が変更されました')
      const data=result.data, select=$('[data-scope]')
      if(!scope){
        select.replaceChildren()
        for(const s of data.scopes){
          const option=document.createElement('option')
          option.value=s.scopeId;option.textContent=s.scopeId+' · '+s.denominatorState;select.append(option)
        }
        scope=select.value||null
        if(scope){load();return}
        $('[data-status]').textContent=data.available?'この版の対象範囲はありません。':'原文カバレッジ台帳が未登録です。'
        $('[data-page]').textContent='';return
      }
      const summary=data.summary, p=summary.sourceProcessing, r=summary.sourceReview
      $('[data-status]').textContent='分母 '+p.state+' · 処理 '+p.numerator+'/'+p.denominator+
        ' · レビュー '+r.numerator+'/'+r.denominator+' · 未処理 '+data.total+
        ' · 世代 '+data.generation+' / v'+data.version
      next=data.nextOffset
      for(const item of data.items){
        const row=document.createElement('tr')
        for(const value of [item.ref,item.category,[...(item.reasons||[]),item.expected==null?'':item.observed+'/'+item.expected].filter(Boolean).join(' · ')]){
          const td=document.createElement('td');td.textContent=value||'—';row.append(td)
        }
        const cell=document.createElement('td'), jump=document.createElement('button')
        jump.textContent='原文マップへ'
        jump.onclick=()=>{
          const target=document.getElementById('source-map-open')
          if(!target)return
          target.dataset.mapScope=scope
          target.dataset.mapReference=item.ref
          dialog.close();target.click()
        }
        cell.append(jump);row.append(cell)
        $('tbody').append(row)
      }
      $('[data-page]').textContent=data.total?String(offset+1)+'–'+Math.min(offset+100,data.total):'0 件'
      $('[data-next]').disabled=next==null
    }catch(error){if(!controller.signal.aborted)$('[data-status]').textContent=error.message}
  }
  $('[data-scope]').onchange=()=>{scope=$('[data-scope]').value;offset=0;load()}
  $('[data-prev]').onclick=()=>{offset=Math.max(0,offset-100);load()}
  $('[data-next]').onclick=()=>{if(next!=null){offset=next;load()}}
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>active?.abort()
  button.onclick=()=>{scope=null;offset=0;next=null;dialog.showModal();load()}
}
