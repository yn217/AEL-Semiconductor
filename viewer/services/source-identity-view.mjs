export function setupSourceIdentity(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview source-identity-view'
  dialog.setAttribute('aria-label','原文版間対応')
  dialog.innerHTML='<header><strong>原文版間対応 · Source ID</strong><button data-close>閉じる</button></header>'+
    '<p>保存済み原文台帳の対応と根拠を表示します。Source ID の継承は検証 PASS を継承しません。</p>'+
    '<form data-doc-search><label>文書ID <input data-doc-query maxlength="200"></label><button>検索</button> '+
    '<button type="button" data-doc-prev>前の文書</button> <button type="button" data-doc-next>次の文書</button></form>'+
    '<div class="identity-controls"><label>文書 <select data-doc></select></label>'+
    '<label>旧版 <select data-old></select></label><label>新版 <select data-new></select></label>'+
    '<button data-more-revs hidden>版一覧を追加</button><button data-compare>比較</button>'+
    '<label>表示側 <select data-side><option value="new">新版</option><option value="old">旧版</option></select></label>'+
    '<label>対応 <select data-relation><option value="">すべて</option></select></label></div>'+
    '<p data-status role="status"></p><div class="decision-scroll"><table><thead><tr><th>Source ID / 種別</th><th>原文</th><th>対応</th></tr></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav>'+
    '<section data-detail aria-label="対応根拠"></section>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  for(const relation of ['UNCHANGED','MOVED','MODIFIED','ADDED','DELETED','SPLIT','MERGED','AMBIGUOUS','UNRESOLVED']){
    const o=document.createElement('option');o.value=relation;o.textContent=relation;$('[data-relation]').append(o)
  }
  let revisions=[],revisionNext=null,active=null,history=[],cursor=0,next=null,edgesTruncated=false
  let edgeRequest=null
  let documentNext=null,documentHistory=[],documentAfter='',documentQuery=''
  const revKey=r=>JSON.stringify([r.revision_id,r.manifest_digest])
  const selected=s=>revisions.find(r=>revKey(r)===$(s).value)
  function options(select,items,value,label){
    select.replaceChildren()
    for(const item of items){const o=document.createElement('option');o.value=value(item);o.textContent=label(item);select.append(o)}
  }
  function revisionsForDocument(){
    const rows=revisions.filter(r=>r.document_id===$('[data-doc]').value)
    for(const sel of ['[data-old]','[data-new]'])options($(sel),rows,revKey,r=>r.revision_id+' · '+r.manifest_digest.slice(0,10))
    if(rows.length){$('[data-old]').value=revKey(rows[Math.max(0,rows.length-2)]);$('[data-new]').value=revKey(rows.at(-1))}
    $('[data-compare]').disabled=rows.length<2
  }
  async function get(params,signal){
    const response=await request('/api/v1/source-identity?'+new URLSearchParams({snapshot:snapshot.snapshotId,...params}),
      {signal,headers:{'X-SAEL-Session':snapshot.session||''}})
    const body=await response.json()
    if(!response.ok||body.snapshotId!==snapshot.snapshotId)throw Error(body.message||'版を取得できません')
    return body.data
  }
  function begin(){active?.abort();edgeRequest?.abort();active=new AbortController();return active.signal}
  async function loadRevisions(append=false){
    const signal=begin();$('[data-status]').textContent='版一覧を取得中…'
    try{
      const document=$('[data-doc]').value
      if(!document){revisions=[];revisionsForDocument();$('[data-more-revs]').hidden=true
        $('[data-status]').textContent='登録済みの文書がありません。';return}
      const data=await get({listDocument:document,after:String(append?revisionNext:0),limit:'100'},signal)
      if(signal.aborted)return
      revisions=append?revisions.concat(data.revisions):data.revisions;revisionNext=data.next
      revisionsForDocument();$('[data-more-revs]').hidden=revisionNext==null
      $('[data-status]').textContent=!data.available?'Source ID 台帳が未登録です。':revisions.length?'比較する版を選択してください。':'登録済みの版がありません。'
    }catch(error){if(!signal.aborted)$('[data-status]').textContent=error.message}
  }
  async function loadDocuments(after='',query=documentQuery){
    const signal=begin();$('[data-status]').textContent='文書一覧を取得中…'
    try{
      const data=await get({catalog:'1',query,docAfter:after,limit:'50'},signal)
      if(signal.aborted)return
      if(!data.available){options($('[data-doc]'),[],x=>x,x=>x);revisions=[];revisionsForDocument()
        $('[data-status]').textContent='Source ID 台帳が未登録です。';return}
      documentAfter=after;documentQuery=query;documentNext=data.next
      options($('[data-doc]'),data.documents,x=>x,x=>x)
      $('[data-doc-prev]').disabled=!documentHistory.length;$('[data-doc-next]').disabled=documentNext==null
      revisions=[];revisionNext=null;history=[];next=null;$('tbody').replaceChildren();$('[data-detail]').replaceChildren()
      await loadRevisions()
    }catch(error){if(!signal.aborted)$('[data-status]').textContent=error.message}
  }
  function detail(item){
    edgeRequest?.abort();edgeRequest=null
    const box=$('[data-detail]');box.replaceChildren()
    const heading=document.createElement('strong');heading.textContent=item.kind+' · '+(item.source_id||'未確定');box.append(heading)
    const comparison=document.createElement('div');comparison.className='identity-comparison';box.append(comparison)
    function pane(label,text){
      const section=document.createElement('section'),title=document.createElement('strong'),pre=document.createElement('pre')
      title.textContent=label;pre.textContent=text;section.append(title,pre);comparison.append(section)
    }
    const side=$('[data-side]').value
    if(side==='old')pane('旧版原文',item.text+(item.textTruncated?' …':''))
    for(const edge of item.edges||[]){
      const p=document.createElement('p');p.textContent=edge.relation+' · '+edge.decision+' · '+edge.evidence.join(', ')+' · '+edge.decided_by;box.append(p)
      if(edge.otherOccurrence)pane(side==='new'?'旧版原文':'新版原文',edge.otherText+(edge.otherTextTruncated?' …':''))
    }
    if(side==='new')pane('新版原文',item.text+(item.textTruncated?' …':''))
    if(!item.edgesComplete){
      const more=document.createElement('button');more.textContent='この要素の対応根拠を全件取得';box.append(more)
      more.onclick=async()=>{
        const old=selected('[data-old]'),fresh=selected('[data-new]')
        if(!old||!fresh)return
        const controller=edgeRequest=new AbortController();more.disabled=true
        try{
          const data=await get({document:old.document_id,oldRevision:old.revision_id,oldManifest:old.manifest_digest,
            newRevision:fresh.revision_id,newManifest:fresh.manifest_digest,side,edgeOccurrence:item.occurrence_id,
            edgeAfter:String(item.edgeAfter||0),limit:'50'},controller.signal)
          if(controller.signal.aborted)return
          item.edges=item.edgeAfter?item.edges.concat(data.items):data.items
          item.edgeAfter=data.next;item.edgesComplete=data.next==null
          detail(item)
        }catch(error){if(!controller.signal.aborted){more.textContent=error.message+' · 再試行';more.disabled=false}}
      }
      return
    }
    if($('[data-side]').value!=='new'||item.source_id)return
    const pending=(item.edges||[]).filter(e=>e.decision==='PROPOSED')
    if(pending.some(e=>['SPLIT','MERGED'].includes(e.relation))){
      const load=document.createElement('button');load.textContent='分割・統合の組を確認';box.append(load)
      load.onclick=async()=>{
        const fresh=selected('[data-new]');if(!fresh)return
        load.disabled=true
        try{
          const params=new URLSearchParams({snapshot:snapshot.snapshotId,document:fresh.document_id,
            revision:fresh.revision_id,manifest:fresh.manifest_digest,occurrence:item.occurrence_id})
          const response=await request('/api/v1/source-identity-group?'+params,{headers:{'X-SAEL-Session':snapshot.session||''}})
          const body=await response.json()
          if(!response.ok||body.snapshotId!==snapshot.snapshotId)throw Error(body.message||'組を取得できません')
          const group=body.data
          comparison.replaceChildren()
          for(const source of group.sources)pane('旧版 · '+source.sourceId,source.text+(source.textTruncated?' …':''))
          for(const target of group.targets)pane('新版 · '+target.occurrenceId,target.text+(target.textTruncated?' …':''))
          load.remove();showForm(group.digest)
        }catch(error){load.textContent=error.message+' · 再取得';load.disabled=false}
      }
      return
    }
    showForm()
    function showForm(groupDigest=null){
    const form=document.createElement('form')
    form.innerHTML='<fieldset><legend>対応レビュー</legend><label>判定 <select name="decision"></select></label> '+
      '<label>原本のプロジェクト相対パス <input name="sourcePath" required></label> '+
      '<label>確認者 <input name="actor" required maxlength="200"></label> '+
      '<label>理由 <input name="reason" required maxlength="1000"></label> '+
      '<button type="submit">確認して保存</button><span role="status"></span></fieldset>'
    const choice=form.elements.decision
    const add=(value,label)=>{const o=document.createElement('option');o.value=value;o.textContent=label;choice.append(o)}
    add('new',groupDigest?'組全体に新しい Source ID を割り当てる':'新しい Source ID を割り当てる')
    if(!groupDigest)for(const id of new Set(pending.map(e=>e.fromSourceId).filter(Boolean)))add(id,'既存 '+id+' を継承')
    form.onsubmit=async event=>{
      event.preventDefault()
      const fresh=selected('[data-new]'), submit=form.querySelector('button'), status=form.querySelector('[role=status]')
      if(!fresh)return
      submit.disabled=true;status.textContent='原本を確認中…'
      try{
        const response=await request('/api/v1/source-identity-review',{method:'POST',
          headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
          body:JSON.stringify({snapshot:snapshot.snapshotId,document:fresh.document_id,revision:fresh.revision_id,
            manifest:fresh.manifest_digest,localId:item.local_id,occurrenceId:item.occurrence_id,
            sourceId:choice.value==='new'?null:choice.value,sourcePath:form.elements.sourcePath.value.trim(),
            actor:form.elements.actor.value.trim(),reason:form.elements.reason.value.trim(),...(groupDigest?{groupDigest}:{})})})
        const result=await response.json()
        if(!response.ok||result.snapshotId!==snapshot.snapshotId)throw Error(result.message||'保存できません')
        await compare(cursor);$('[data-status]').textContent+=' · レビューを保存しました。'
      }catch(error){status.textContent=error.message;submit.disabled=false}
    }
    box.append(form)
    }
  }
  async function compare(start=0){
    const old=selected('[data-old]'),fresh=selected('[data-new]')
    if(!old||!fresh||revKey(old)===revKey(fresh)){$('[data-status]').textContent='異なる版を選択してください。';return}
    const signal=begin();$('[data-status]').textContent='対応を取得中…';$('[data-next]').disabled=true
    try{
      const relation=$('[data-relation]').value
      const data=await get({document:old.document_id,oldRevision:old.revision_id,oldManifest:old.manifest_digest,
        newRevision:fresh.revision_id,newManifest:fresh.manifest_digest,side:$('[data-side]').value,after:String(start),limit:'50',
        ...(relation?{relation}:{})},signal)
      if(signal.aborted)return
      cursor=start;next=data.next;edgesTruncated=data.edgesTruncated;$('tbody').replaceChildren();$('[data-detail]').replaceChildren()
      for(const item of data.items){
        item.edgesComplete=!data.edgesTruncated
        const tr=document.createElement('tr')
        const first=document.createElement('td'),b=document.createElement('button')
        b.textContent=(item.source_id||'未確定')+' · '+item.kind;b.onclick=()=>detail(item);first.append(b)
        const text=document.createElement('td');text.textContent=item.text.slice(0,180)+(item.text.length>180?' …':'')
        const state=document.createElement('td');state.textContent=(item.edges||[]).map(e=>e.relation+' / '+e.decision).join(' · ')||'対応なし／未確認'
        tr.append(first,text,state);$('tbody').append(tr)
      }
      $('[data-status]').textContent='保存済み版の比較 · '+data.items.length+' 件'+(data.edgesTruncated?' · 対応候補の一部を省略':'')
      $('[data-page]').textContent='位置 '+cursor;$('[data-prev]').disabled=!history.length;$('[data-next]').disabled=next==null
    }catch(error){if(!signal.aborted)$('[data-status]').textContent=error.message}
  }
  $('[data-doc]').onchange=()=>{revisions=[];revisionNext=null;history=[];next=null;$('tbody').replaceChildren();$('[data-detail]').replaceChildren();loadRevisions()}
  $('[data-doc-search]').onsubmit=e=>{e.preventDefault();documentHistory=[];loadDocuments('',$('[data-doc-query]').value.trim())}
  $('[data-doc-next]').onclick=()=>{if(documentNext!=null){documentHistory.push(documentAfter);loadDocuments(documentNext)}}
  $('[data-doc-prev]').onclick=()=>{if(documentHistory.length)loadDocuments(documentHistory.pop())}
  $('[data-more-revs]').onclick=()=>loadRevisions(true)
  $('[data-compare]').onclick=()=>{history=[];compare()}
  $('[data-side]').onchange=()=>{history=[];compare()}
  $('[data-relation]').onchange=()=>{
    const relation=$('[data-relation]').value
    if(relation==='DELETED')$('[data-side]').value='old'
    if(relation==='ADDED')$('[data-side]').value='new'
    history=[];compare()
  }
  $('[data-next]').onclick=()=>{if(next!=null){history.push(cursor);compare(next)}}
  $('[data-prev]').onclick=()=>{if(history.length)compare(history.pop())}
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>active?.abort()
  button.onclick=()=>{revisions=[];history=[];documentHistory=[];documentQuery='';$('[data-doc-query]').value='';dialog.showModal();loadDocuments()}
}
