export function setupIpPerspectiveView(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','IP別抽出観点')
  dialog.innerHTML='<header><strong>IP別抽出観点</strong><button data-close>閉じる</button></header>'+
    '<label>原文範囲 <select data-coverage></select></label> '+
    '<label>IP階層 <select data-ip><option value="">すべて</option></select></label>'+
    '<p role="status" data-status></p><button data-issues>帰属・対象外の詳細</button><div class="decision-scroll"><table><thead><tr>'+
    '<th>IP範囲</th><th>原文</th><th>Pack / 観点</th><th>適用状態</th></tr></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav>'+
    '<pre data-detail tabindex="0">行を選択すると質問と原文位置を表示します。</pre>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  let coverage=null,offset=0,next=null,active=null,details=null
  async function load(){
    active?.abort()
    const controller=active=new AbortController()
    const params=new URLSearchParams({snapshot:snapshot.snapshotId,offset:String(offset),limit:'50'})
    if(coverage)params.set('scope',coverage)
    if($('[data-ip]').value)params.set('ipScope',$('[data-ip]').value)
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
      select.replaceChildren(new Option('すべて',''))
      for(const s of data.scopes)select.append(new Option((s.parent?s.parent+' / ':'')+s.id+' · '+s.status,s.id))
      select.value=chosen
      for(const item of data.items){
        const tr=document.createElement('tr')
        for(const value of [item.scopeId,item.occurrenceId,item.packId+' / '+item.perspectiveId,
          item.result?item.result.disposition+' · '+item.result.reviewState:item.state+' · 未処理']){
          const td=document.createElement('td');td.textContent=value;tr.append(td)
        }
        tr.tabIndex=0
        const show=()=>{$('[data-detail]').textContent=JSON.stringify(item,null,2)}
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
  $('[data-coverage]').onchange=()=>{coverage=$('[data-coverage]').value;offset=0;$('[data-ip]').value='';load()}
  $('[data-ip]').onchange=()=>{offset=0;load()}
  $('[data-issues]').onclick=()=>{$('[data-detail]').textContent=JSON.stringify(details,null,2)}
  $('[data-prev]').onclick=()=>{offset=Math.max(0,offset-50);load()}
  $('[data-next]').onclick=()=>{if(next!=null){offset=next;load()}}
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>active?.abort()
  button.onclick=()=>{coverage=null;offset=0;$('[data-ip]').value='';dialog.showModal();load()}
}
