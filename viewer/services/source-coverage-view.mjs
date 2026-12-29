export function setupSourceCoverage(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','原文カバレッジ')
  dialog.innerHTML='<header><strong>原文カバレッジ</strong><button data-close>閉じる</button></header>'+
    '<p>原文の処理・判断・レビューを別々に集計します。意味的網羅性は未判定です。</p>'+
    '<label>対象範囲 <select data-scope></select></label><p role="status" data-status></p>'+
    '<section><h4>文書別の分母・処理・承認</h4><button data-all-docs>全原文</button>'+
    '<div data-documents></div><nav><button data-doc-prev>前の文書</button><span data-doc-page></span>'+
    '<button data-doc-next>次の文書</button></nav><p data-document-status></p></section>'+
    '<div class="decision-scroll"><table><thead><tr><th>原文ID</th><th>未処理区分</th><th>詳細</th><th>原文</th></tr></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  let scope=null,offset=0,next=null,active=null,source=null,documentOffset=0,documentNext=null
  async function load(){
    active?.abort()
    const controller=active=new AbortController()
    const params=new URLSearchParams({snapshot:snapshot.snapshotId,offset:String(offset),limit:'100'})
    if(scope)params.set('scope',scope)
    if(scope){params.set('documentOffset',String(documentOffset));if(source)params.set('source',source)}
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
      $('[data-status]').textContent='全体 分母 '+p.state+' · 処理 '+p.numerator+'/'+p.denominator+
        ' · レビュー '+r.numerator+'/'+r.denominator+
        (summary.approvalAgainstExpected?' · 有効承認 '+summary.approvalAgainstExpected.numerator+'/'+summary.approvalAgainstExpected.denominator+
          ' · 完了残件 '+summary.completionRemaining:'')+' · 表示残件 '+data.total+
        ' · 世代 '+data.generation+' / v'+data.version
      next=data.nextOffset
      const docs=$('[data-documents]');docs.replaceChildren()
      documentNext=data.documents?.nextOffset??null
      $('[data-doc-prev]').disabled=documentOffset===0
      $('[data-doc-next]').disabled=documentNext===null
      $('[data-doc-page]').textContent=data.documents?.total?
        (documentOffset+1)+'–'+Math.min(documentOffset+100,data.documents.total)+' / '+data.documents.total:'0 件'
      $('[data-all-docs]').setAttribute('aria-pressed',String(!source))
      for(const doc of data.documents?.items||[]){
        const b=document.createElement('button')
        b.textContent=doc.sourceId+' · '+doc.denominatorState+' · 処理 '+doc.processed+'/'+(doc.denominator??'?')+
          ' · 承認 '+doc.approved+'/'+(doc.denominator??'?')
        b.setAttribute('aria-pressed',String(source===doc.sourceId))
        b.onclick=()=>{source=doc.sourceId;offset=0;load()};docs.append(b)
      }
      const selected=data.selectedDocument
      $('[data-document-status]').textContent=selected?
        selected.sourceId+' · '+selected.denominatorState+' · 観測 '+selected.observed+
        ' · 未処理 '+selected.unprocessed+' · 未分解/不一致 unit '+selected.incompleteUnits+
        (selected.unresolvedReferences?' · 未解決参照あり':'')+' · 全体分母は変更しません。':'全原文の残件を表示しています。'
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
  $('[data-scope]').onchange=()=>{scope=$('[data-scope]').value;offset=0;source=null;documentOffset=0;load()}
  $('[data-all-docs]').onclick=()=>{source=null;offset=0;load()}
  $('[data-doc-prev]').onclick=()=>{documentOffset=Math.max(0,documentOffset-100);load()}
  $('[data-doc-next]').onclick=()=>{if(documentNext!==null){documentOffset=documentNext;load()}}
  $('[data-prev]').onclick=()=>{offset=Math.max(0,offset-100);load()}
  $('[data-next]').onclick=()=>{if(next!=null){offset=next;load()}}
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>active?.abort()
  button.onclick=()=>{scope=null;offset=0;next=null;source=null;documentOffset=0;documentNext=null;dialog.showModal();load()}
}
