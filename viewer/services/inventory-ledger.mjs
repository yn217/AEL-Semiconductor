export function setupInventoryLedger(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','仕様書取り込み台帳')
  dialog.innerHTML='<header><strong>仕様書取り込み台帳</strong><button data-close>閉じる</button></header>'+
    '<p>取り込み結果は原文の抽出状態を示します。要求の意味的網羅性は未判定です。</p>'+
    '<nav><button data-start>取り込み・再開</button><button data-cancel disabled>取消</button>'+
    '<span role="status" data-job></span></nav>'+
    '<p role="status" data-status></p><div class="decision-scroll"><table><thead><tr>'+
    '<th>文書・単位</th><th>版・形式</th><th>状態</th><th>診断・未処理範囲</th></tr></thead><tbody></tbody></table></div>'+
    '<nav><button data-root>文書一覧</button><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav>'
  document.body.append(dialog)
  const $=selector=>dialog.querySelector(selector)
  let documentId=null,offset=0,next=null,active=null,jobId=null,jobRequest=null,timer=null
  const cell=(row,text)=>{
    const td=document.createElement('td')
    td.textContent=text??'—';row.append(td);return td
  }
  function openPdf(id,page=1){
    const tab=window.open('about:blank','_blank')
    if(!tab){$('[data-job]').textContent='PDF表示には新しいタブを許可してください。';return}
    tab.opener=null
    tab.document.body.textContent='原本を確認中…'
    const params=new URLSearchParams({snapshot:snapshot.snapshotId,document:id})
    request('/api/v1/specification-inventory-original?'+params,{
      headers:{'X-SAEL-Session':snapshot.session||''}})
      .then(async response=>{
        if(!response.ok)throw Error('原本が変更されたか、表示できません。台帳を再開してください。')
        const blob=await response.blob(), url=URL.createObjectURL(blob)
        if(tab.closed){URL.revokeObjectURL(url);return}
        tab.location.replace(url+'#page='+page)
        const cleanup=setInterval(()=>{
          if(tab.closed){clearInterval(cleanup);URL.revokeObjectURL(url)}
        },5000)
      }).catch(error=>{tab.close();$('[data-job]').textContent=error.message})
  }
  function pdfButton(row,id,page,label){
    const button=document.createElement('button')
    button.textContent=label;button.onclick=()=>openPdf(id,page)
    row.append(button)
  }
  let selectedFormat=null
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
        open.onclick=()=>{documentId=doc.documentId;selectedFormat=doc.format;offset=0;load()}
        td.append(open)
        if(doc.format==='pdf'&&doc.sha256)pdfButton(td,doc.documentId,1,'原本PDF')
        const version=cell(row,[doc.revisionId,doc.format,doc.byteLength==null?null:doc.byteLength+' bytes'].filter(Boolean).join(' · '))
        if(doc.sha256){
          const hash=document.createElement('div')
          hash.textContent='SHA-256 · '+doc.sha256
          hash.style.overflowWrap='anywhere';version.append(hash)
        }
        cell(row,doc.status)
        cell(row,[...(doc.diagnostics||[]).map(d=>[d.code,d.note].filter(Boolean).join(' ')),
          ...(doc.aliasCandidates||[]).map(path=>'同一ハッシュ候補 '+path),
          ...(doc.unprocessedRanges||[]).map(r=>'未処理 '+r.join('–'))].join(' · '))
        body.append(row)
      }
      for(const unit of data.units){
        const row=document.createElement('tr')
        const location=cell(row,'単位 '+unit.unit)
        if(selectedFormat==='pdf')pdfButton(location,documentId,unit.unit,'原本ページ')
        cell(row,unit.processingKey?.slice(0,12))
        cell(row,unit.status);cell(row,unit.note||unit.error);body.append(row)
      }
      $('[data-next]').disabled=next==null
    }catch(error){if(!controller.signal.aborted)$('[data-status]').textContent=error.message}
  }
  async function jobAction(action){
    jobRequest?.abort()
    const controller=jobRequest=new AbortController()
    clearTimeout(timer)
    try{
      let response
      if(action==='start'||action==='cancel'){
        response=await request('/api/v1/specification-inventory',{method:'POST',signal:controller.signal,
          headers:{'Content-Type':'application/json','X-SAEL-Confirm':'yes','X-SAEL-Session':snapshot.session||''},
          body:JSON.stringify({snapshot:snapshot.snapshotId,action,...(action==='cancel'?{jobId}:{})})})
      }else{
        const params=new URLSearchParams({snapshot:snapshot.snapshotId})
        if(jobId)params.set('job',jobId)
        response=await request('/api/v1/specification-inventory-job?'+params,{
          signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      }
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'取り込み状態を取得できません')
      if(controller.signal.aborted)return
      const job=result.data
      jobId=job?.jobId||null
      const running=job?.state==='RUNNING'
      $('[data-start]').disabled=running
      $('[data-cancel]').disabled=!running||job.cancelRequested
      $('[data-job]').textContent=job?(job.state+(job.cancelRequested?' · 取消待ち':'')+(job.error?' · '+job.error:'')):''
      if(running)timer=setTimeout(()=>jobAction('poll'),1000)
      else if(job){jobId=null;load()}
    }catch(error){
      if(!controller.signal.aborted){
        $('[data-job]').textContent=error.message
        $('[data-start]').disabled=false
      }
    }
  }
  $('[data-start]').onclick=()=>{jobId=null;$('[data-start]').disabled=true;jobAction('start')}
  $('[data-cancel]').onclick=()=>{$('[data-cancel]').disabled=true;jobAction('cancel')}
  $('[data-close]').onclick=()=>dialog.close()
  $('[data-root]').onclick=()=>{documentId=null;offset=0;load()}
  $('[data-prev]').onclick=()=>{offset=Math.max(0,offset-100);load()}
  $('[data-next]').onclick=()=>{if(next!=null){offset=next;load()}}
  dialog.onclose=()=>{active?.abort();jobRequest?.abort();clearTimeout(timer)}
  button.onclick=()=>{documentId=null;offset=0;jobId=null;dialog.showModal();load();jobAction('poll')}
}
