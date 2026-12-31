export function setupSourceMap(button,{request,snapshot}){
  const d=document.createElement('dialog')
  d.className='decision-preview'
  d.style.cssText='width:min(1150px,94vw);max-width:94vw;max-height:90vh;overflow:auto'
  d.setAttribute('aria-label','原文 Coverage Map')
  d.innerHTML='<header><strong>原文 Coverage Map</strong> <button data-close>閉じる</button></header>'+
    '<p>原文台帳に記録された位置と判定を表示します。位置が未確定の箇所は推測しません。</p>'+
    '<label>範囲 <select data-scope></select></label> <label>文書 <select data-source></select></label> '+
    '<label>レイヤー <select data-layer></select></label> <label>状態 <select data-state></select></label> <button data-refresh>最新版を取得</button>'+
    '<form data-doc-find><label>文書ID <input data-doc-query maxlength="128"></label><button>文書を検索</button> '+
    '<button type="button" data-doc-prev>前の文書</button> <span data-doc-count></span> <button type="button" data-doc-next>次の文書</button></form>'+
    '<form data-find><label>原文・要素・要求ID <input data-ref required></label> <button>関連原文を検索</button></form>'+
    '<section data-locations hidden><p data-location-status role="status"></p><div data-location-list></div>'+
    '<button data-location-prev>前へ</button> <button data-location-next>次へ</button></section>'+
    '<p role="status" data-status></p><div style="display:grid;grid-template-columns:minmax(0,2fr) minmax(180px,1fr);gap:1rem">'+
    '<section><div style="max-height:52vh;overflow:auto"><table><thead><tr><th>要素</th><th>位置</th><th>状態</th></tr></thead>'+
    '<tbody data-rows></tbody></table></div><nav><button data-prev>前へ</button> <button data-next>次へ</button></nav></section>'+
    '<section data-inspector><h3>選択要素</h3><pre data-detail style="white-space:pre-wrap;overflow-wrap:anywhere"></pre><div data-requirements></div>'+
    '<h3>観点別の処理と承認</h3><p data-obligation-summary role="status"></p>'+
    '<label>観点 <select data-perspective></select></label><pre data-obligation style="white-space:pre-wrap;overflow-wrap:anywhere"></pre>'+
    '<h3>原文</h3><div data-original style="max-height:60vh;overflow:auto;white-space:pre-wrap"></div></section></div>'
  document.body.append(d)
  const $=s=>d.querySelector(s), sc=$('[data-scope]'), src=$('[data-source]'), layer=$('[data-layer]'), status=$('[data-status]')
  let token='',offset=0,next=null,serial=0,abort,selectionSerial=0,pendingEntry=null
  let docAbort,docOffset=0,docNext=null,docSerial=0,docQuery=''
  let lookupAbort,lookupSerial=0,lookupOffset=0,lookupNext=null,lookupRef=''
  let obligationRows=[]
  const node=(tag,text)=>{const e=document.createElement(tag);if(text!=null)e.textContent=String(text);return e}
  function options(select,values){select.replaceChildren();for(const [id,name] of values){const o=node('option',name);o.value=id;select.append(o)}}
  options($('[data-state]'),[['','すべて'],...['PENDING','QUEUED','RUNNING','PARTIAL','COMPLETE','FAILED','CANCELLED','STALE',
    'UNKNOWN','UNPARSED','LINKED','EXTRACTED','NO_REQUIREMENT','NOT_APPLICABLE','UNCERTAIN','CONFLICT',
    'IN_REVIEW','APPROVED','REJECTED','STRUCTURE_AVAILABLE'].map(s=>[s,s])])
  function showDocuments(data){
    const selected=src.value,docs=data.documents.map(x=>[x.id,x.id])
    if(selected&&!docs.some(([id])=>id===selected))docs.unshift([selected,selected])
    options(src,[['','すべて'],...docs]);src.value=selected
    docNext=data.documentNext
    $('[data-doc-prev]').disabled=docOffset===0;$('[data-doc-next]').disabled=docNext==null
    $('[data-doc-count]').textContent=data.documentTotal+' 文書 · '+(data.documents.length?docOffset+1:0)+'–'+(docOffset+data.documents.length)
  }
  async function documentPage(start=0,query=docQuery){
    if(!token)return
    docAbort?.abort();docAbort=new AbortController()
    const id=++docSerial
    try{
      const data=await read({scope:sc.value,map:token,catalog:'only',docQuery:query,docOffset:String(start)},docAbort.signal)
      if(id!==docSerial)return
      docOffset=start;docQuery=query;showDocuments(data)
    }catch(e){if(id===docSerial&&e.name!=='AbortError')$('[data-doc-count]').textContent=e.message}
  }
  function showPerspective(){
    const p=obligationRows.find(x=>x.id===$('[data-perspective]').value)
    $('[data-obligation]').textContent=p?JSON.stringify(p,null,2):''
  }
  $('[data-perspective]').onchange=showPerspective
  async function read(params,signal){
    const q=new URLSearchParams({snapshot:snapshot.snapshotId,...params})
    const res=await request('/api/v1/source-coverage-map?'+q,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
    if(!res.ok)throw Error(res.status===409?'原文台帳が変更されました。最新版を取得してください。':'原文マップを取得できません。')
    const body=await res.json()
    if(body.snapshotId!==snapshot.snapshotId)throw Error('表示版が変更されました。')
    return body.data
  }
  function jump(location){
    src.value='';layer.value='L02';$('[data-state]').value='';offset=location.offset;pendingEntry=location.entryId
    load()
  }
  async function find(reference,start=0){
    lookupAbort?.abort();lookupAbort=new AbortController()
    const id=++lookupSerial, panel=$('[data-locations]'), list=$('[data-location-list]'), message=$('[data-location-status]')
    lookupRef=reference;lookupOffset=start;lookupNext=null;panel.hidden=false;list.replaceChildren()
    $('[data-location-prev]').disabled=start===0;$('[data-location-next]').disabled=true
    message.textContent='関連原文を取得中…'
    try{
      const result=await read({scope:sc.value,map:token,locate:reference,offset:String(start)},lookupAbort.signal)
      if(id!==lookupSerial)return
      lookupNext=result.nextOffset
      message.textContent=reference+' · '+result.total+' 件'
      for(const location of result.locations){
        const b=node('button',location.sourceId+' · '+location.entryId)
        b.type='button';b.onclick=()=>jump(location);list.append(b)
      }
      $('[data-location-next]').disabled=lookupNext==null
    }catch(e){if(id===lookupSerial&&e.name!=='AbortError')message.textContent=e.message}
  }
  function clearLookup(){
    lookupSerial++;lookupAbort?.abort();$('[data-locations]').hidden=true
    $('[data-location-list]').replaceChildren()
  }
  function openPdf(entry,page){
    const tab=window.open('about:blank','_blank'), original=$('[data-original]')
    if(!tab){original.textContent='PDF表示には新しいタブを許可してください。';return}
    tab.opener=null
    tab.document.body.textContent='原本を確認中…'
    const q=new URLSearchParams({snapshot:snapshot.snapshotId,scope:sc.value,map:token,entry})
    request('/api/v1/source-coverage-pdf?'+q,{headers:{'X-SAEL-Session':snapshot.session||''}})
      .then(async res=>{
        if(!res.ok)throw Error('原本が変更されたか、表示できません。')
        const url=URL.createObjectURL(await res.blob())
        if(tab.closed){URL.revokeObjectURL(url);return}
        tab.location.replace(url+'#page='+page)
        const cleanup=setInterval(()=>{if(tab.closed){clearInterval(cleanup);URL.revokeObjectURL(url)}},5000)
      }).catch(e=>{tab.close();original.textContent=e.message})
  }
  function showPdfPreview(original,preview){
    const controls=node('div'), viewport=node('div'), frame=node('div'), image=node('img')
    const zoom=node('input'), label=node('span'), focus=node('button','選択領域へ'), expand=node('button','原文を広く表示')
    zoom.type='range';zoom.min='100';zoom.max='400';zoom.step='25';zoom.value='100'
    zoom.setAttribute('aria-label','PDF拡大率')
    focus.type=expand.type='button';focus.disabled=!preview.overlay
    viewport.style.cssText='overflow:auto;max-height:45vh;border:1px solid var(--border,#777)'
    frame.style.cssText='position:relative;width:100%;line-height:0'
    image.style.cssText='width:100%;height:auto;display:block;max-width:none'
    image.alt='原本PDF p.'+preview.page
    image.src='data:image/png;base64,'+preview.image
    frame.append(image)
    let mark
    if(preview.overlay){
      const [x0,y0,x1,y1]=preview.overlay;mark=node('div')
      mark.style.cssText=`position:absolute;pointer-events:none;box-sizing:border-box;border:2px solid #e59a22;background:#f4b54435;left:${x0*100}%;top:${y0*100}%;width:${(x1-x0)*100}%;height:${(y1-y0)*100}%`
      frame.append(mark)
    }else original.append(node('p','領域座標は未確定です。ページのみ表示します。'))
    const center=()=>{
      if(!mark)return
      const m=mark.getBoundingClientRect(), v=viewport.getBoundingClientRect()
      viewport.scrollLeft+=m.left-v.left+(m.width-v.width)/2
      viewport.scrollTop+=m.top-v.top+(m.height-v.height)/2
    }
    image.addEventListener('load',center,{once:true})
    zoom.oninput=()=>{frame.style.width=zoom.value+'%';label.textContent=zoom.value+'%';center()}
    label.textContent='100%';focus.onclick=center
    let wide=false
    expand.onclick=()=>{
      wide=!wide
      const inspector=$('[data-inspector]'), table=inspector.previousElementSibling
      table.hidden=wide;inspector.parentElement.style.gridTemplateColumns=wide?'minmax(0,1fr)':'minmax(0,2fr) minmax(180px,1fr)'
      expand.textContent=wide?'分割表示に戻す':'原文を広く表示';center()
    }
    controls.append(zoom,label,focus,expand);viewport.append(frame);original.append(controls,viewport)
  }
  async function load(reset=false){
    if(reset){token='';offset=0;docOffset=0;docNext=null;docQuery='';docSerial++;docAbort?.abort();$('[data-doc-query]').value=''}
    const id=++serial;selectionSerial++;$('[data-original]').replaceChildren();$('[data-detail]').textContent=''
    obligationRows=[];options($('[data-perspective]'),[]);$('[data-obligation]').textContent='';$('[data-obligation-summary]').textContent=''
    $('[data-requirements]').replaceChildren();abort?.abort();abort=new AbortController()
    status.textContent='取得中…'
    try{
      if(!sc.options.length){
        const list=await read({},abort.signal);if(id!==serial)return
        options(sc,list.scopes.map(s=>[s.scopeId,s.scopeId]))
        if(!sc.value){status.textContent='原文台帳の対象範囲がありません。';return}
      }
      const p={scope:sc.value,offset:String(offset)}
      if(token){p.map=token;p.catalog='0'}
      else p.docLimit='100'
      if(src.value)p.source=src.value
      if(layer.value)p.layer=layer.value
      if($('[data-state]').value)p.state=$('[data-state]').value
      const data=await read(p,abort.signal);if(id!==serial)return
      token=data.mapSnapshotId
      const oldSource=src.value,oldLayer=layer.value
      if(data.documents&&data.layers){
        showDocuments(data);src.value=oldSource
        options(layer,data.layers.map(x=>[x.id,x.id+' '+x.name]));layer.value=oldLayer||'L02'
      }
      const rows=$('[data-rows]');rows.replaceChildren()
      for(const r of data.items){
        const tr=node('tr'),c=node('td'),b=node('button',r.id);b.type='button'
        b.onclick=async()=>{
          const selected=++selectionSerial, original=$('[data-original]')
          obligationRows=[];options($('[data-perspective]'),[]);$('[data-obligation]').textContent=''
          $('[data-obligation-summary]').textContent='観点を取得中…'
          $('[data-detail]').textContent=JSON.stringify(r,null,2);original.textContent='取得中…'
          const links=$('[data-requirements]');links.replaceChildren()
          for(const requirement of r.requirements){
            const link=node('button',requirement+' の関連原文');link.type='button'
            link.onclick=()=>{$('[data-ref]').value=requirement;find(requirement)};links.append(link)
          }
          read({scope:sc.value,map:token,obligations:r.id},abort.signal).then(data=>{
            if(selected!==selectionSerial)return
            if(!data.available){$('[data-obligation-summary]').textContent='対応する観点義務はありません。';return}
            obligationRows=data.perspectives
            options($('[data-perspective]'),obligationRows.map(p=>[p.id,p.id+' '+p.name]))
            $('[data-obligation-summary]').textContent='処理 '+data.processedCount+'/'+data.expectedCount+
              ' · 承認 '+data.approvedCount+'/'+data.expectedCount+' · '+data.denominatorState
            showPerspective()
          }).catch(e=>{if(selected===selectionSerial&&e.name!=='AbortError')$('[data-obligation-summary]').textContent=e.message})
          try{
            const data=await read({scope:sc.value,map:token,entry:r.id},abort.signal)
            if(selected!==selectionSerial)return
            original.replaceChildren()
            if(data.reason==='NATIVE_PDF_AVAILABLE'){
              const b=node('button','原本PDF p.'+data.locator.page+' を開く')
              b.onclick=()=>openPdf(r.id,data.locator.page)
              original.append(b,node('p','PDFページを取得中…'))
              const preview=await read({scope:sc.value,map:token,preview:r.id},abort.signal)
              if(selected!==selectionSerial)return
              original.lastChild.remove()
              showPdfPreview(original,preview);return
            }
            if(!data.available){original.textContent='原文表示を利用できません。位置情報を確認してください。';return}
            for(const [i,line] of data.lines.entries()){
              const number=data.firstLine+i, row=node('div',number+'  '+line)
              if(number>=data.locator.startLine&&number<=data.locator.endLine)row.style.background='var(--bar)'
              original.append(row)
            }
            if(data.truncated)original.append(node('p','表示範囲の続きがあります。'))
          }catch(e){if(selected===selectionSerial&&e.name!=='AbortError')original.textContent=e.message}
        }
        c.append(b);tr.append(c,node('td',r.position||(r.locator?.startLine?'L'+r.locator.startLine:r.locator?.page?'p.'+r.locator.page:'位置未確定')),node('td',r.layers[layer.value]||'UNKNOWN'));rows.append(tr)
        if(pendingEntry===r.id){pendingEntry=null;b.click()}
      }
      next=data.nextOffset;$('[data-prev]').disabled=offset===0;$('[data-next]').disabled=next==null
      status.textContent='Generation '+data.generation+' · '+data.total+' 件 · '+(offset+1)+'–'+Math.min(offset+data.items.length,data.total)
    }catch(e){if(id===serial&&e.name!=='AbortError')status.textContent=e.message}
  }
  $('[data-close]').onclick=()=>d.close()
  d.addEventListener('close',()=>{serial++;abort?.abort();docSerial++;docAbort?.abort();clearLookup()
    document.dispatchEvent(new CustomEvent('sael:source-map-closed'))})
  $('[data-doc-find]').onsubmit=e=>{e.preventDefault();documentPage(0,$('[data-doc-query]').value.trim())}
  $('[data-doc-prev]').onclick=()=>documentPage(Math.max(0,docOffset-100))
  $('[data-doc-next]').onclick=()=>{if(docNext!=null)documentPage(docNext)}
  sc.onchange=()=>{clearLookup();options(src,[]);load(true)}
  src.onchange=()=>{offset=0;load()}
  layer.onchange=()=>{offset=0;$('[data-state]').value='';load()}
  $('[data-state]').onchange=()=>{offset=0;load()}
  $('[data-refresh]').onclick=()=>load(true)
  $('[data-find]').onsubmit=e=>{e.preventDefault();if(sc.value&&token)find($('[data-ref]').value.trim())}
  $('[data-location-prev]').onclick=()=>find(lookupRef,Math.max(0,lookupOffset-50))
  $('[data-location-next]').onclick=()=>{if(lookupNext!=null)find(lookupRef,lookupNext)}
  $('[data-prev]').onclick=()=>{offset=Math.max(0,offset-50);load()}
  $('[data-next]').onclick=()=>{if(next!=null){offset=next;load()}}
  button.onclick=async()=>{
    d.showModal()
    const scopeId=button.dataset.mapScope, reference=button.dataset.mapReference
    delete button.dataset.mapScope;delete button.dataset.mapReference
    if(scopeId&&reference){
      try{
        const list=await read({},undefined)
        options(sc,list.scopes.map(s=>[s.scopeId,s.scopeId]));sc.value=scopeId
        if(sc.value!==scopeId)throw Error('対象範囲が利用できません。')
        options(src,[]);options(layer,[]);token=''
        const found=await read({scope:scopeId,locate:reference},undefined)
        offset=found.offset;pendingEntry=found.entryId
      }catch(e){status.textContent=e.message;return}
    }
    load()
  }
}
