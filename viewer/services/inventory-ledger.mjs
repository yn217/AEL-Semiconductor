export function setupInventoryLedger(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','仕様書取り込み台帳')
  dialog.innerHTML='<header><strong>仕様書取り込み台帳</strong><button data-close>閉じる</button></header>'+
    '<p>取り込み結果は原文の抽出状態を示します。要求の意味的網羅性は未判定です。</p>'+
    '<p role="status" data-status></p><div class="decision-scroll"><table><thead><tr>'+
    '<th>文書・単位</th><th>版・形式</th><th>状態</th><th>診断・未処理範囲</th></tr></thead><tbody></tbody></table></div>'+
    '<nav><button data-root>文書一覧</button><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav>'
  document.body.append(dialog)
  const $=selector=>dialog.querySelector(selector)
  let documentId=null,offset=0,next=null,active=null
  const cell=(row,text)=>{
    const td=document.createElement('td')
    td.textContent=text??'—';row.append(td);return td
  }
  async function load(){
    active?.abort()
    const controller=active=new AbortController(), body=$('tbody')
    body.replaceChildren()
    $('[data-status]').textContent='台帳を取得中…'
    $('[data-prev]').disabled=offset===0
    $('[data-next]').disabled=true
    $('[data-root]').disabled=!documentId
    const params=new URLSearchParams({snapshot:snapshot.snapshotId,offset:String(offset),limit:'100'})
    if(documentId)params.set('document',documentId)
    try{
      const response=await request('/api/v1/specification-inventory?'+params,{
        signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'台帳を取得できません')
      if(controller.signal.aborted)return
      if(result.snapshotId!==snapshot.snapshotId)throw Error('表示版が変更されました')
      const data=result.data
      next=data.nextOffset
      $('[data-status]').textContent=!data.available?'台帳がありません。spec_inventory.py で取り込みを実行してください。':
        '取り込み版 '+data.snapshotId+' · '+data.total+' 件'
      $('[data-page]').textContent=data.available?String(offset+1)+'–'+Math.min(offset+100,data.total):''
      for(const doc of data.documents){
        const row=document.createElement('tr'), td=cell(row,'')
        const open=document.createElement('button')
        open.textContent=doc.relativePath
        open.onclick=()=>{documentId=doc.documentId;offset=0;load()}
        td.append(open)
        cell(row,[doc.revisionId,doc.format,doc.byteLength==null?null:doc.byteLength+' bytes'].filter(Boolean).join(' · '))
        cell(row,doc.status)
        cell(row,[...(doc.diagnostics||[]).map(d=>d.code),
          ...(doc.unprocessedRanges||[]).map(r=>r.join('–'))].join(' · '))
        body.append(row)
      }
      for(const unit of data.units){
        const row=document.createElement('tr')
        cell(row,'単位 '+unit.unit);cell(row,unit.processingKey?.slice(0,12))
        cell(row,unit.status);cell(row,unit.note||unit.error);body.append(row)
      }
      $('[data-next]').disabled=next==null
    }catch(error){if(!controller.signal.aborted)$('[data-status]').textContent=error.message}
  }
  $('[data-close]').onclick=()=>dialog.close()
  $('[data-root]').onclick=()=>{documentId=null;offset=0;load()}
  $('[data-prev]').onclick=()=>{offset=Math.max(0,offset-100);load()}
  $('[data-next]').onclick=()=>{if(next!=null){offset=next;load()}}
  dialog.onclose=()=>active?.abort()
  button.onclick=()=>{documentId=null;offset=0;dialog.showModal();load()}
}
