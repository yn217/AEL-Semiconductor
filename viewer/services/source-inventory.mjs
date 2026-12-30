const kinds={heading:'見出し',paragraph:'段落',list_item:'箇条書き',table_header:'表見出し',
  table_cell:'表セル',footnote:'脚注',code_block:'コードブロック',unparsed:'未解析の長い行'}
const states={extracted:'抽出済み',partial:'一部関連付け',unprocessed:'未処理'}

// Source spans use one-based columns and an exclusive end.
export function inventorySpan(unit){
  const {startLine,startColumn,endLine,endColumn}=unit
  if(![startLine,startColumn,endLine,endColumn].every(n=>Number.isSafeInteger(n)&&n>0)||
    endLine<startLine||(endLine===startLine&&endColumn<startColumn))return null
  return {startLine,startColumn,endLine,endColumn:
    endLine===startLine&&endColumn===startColumn?endColumn+1:endColumn}
}

export function setupSourceInventory(button,{request,snapshot,files}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','原文棚卸し')
  dialog.innerHTML='<header><strong>原文棚卸し</strong><button data-close>閉じる</button></header>'+
    '<p>仕様原文の単位と要求アンカーの包含を確認します。抽出済みは承認や検証合格を意味しません。</p>'+
    '<label>仕様書 <select data-file></select></label> <label>状態 <select data-state>'+
    '<option value="">すべて</option><option value="unprocessed">未処理</option>'+
    '<option value="partial">一部関連付け</option><option value="extracted">抽出済み</option></select></label>'+
    '<label>種類 <select data-kind><option value="">すべて</option></select></label>'+
    '<p role="status" data-status></p><div class="decision-scroll"><table><thead><tr>'+
    '<th>位置</th><th>種類</th><th>状態</th><th>アンカー</th><th>原文</th></tr></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav>'+
    '<section data-preview aria-label="選択した原文単位"></section>'
  document.body.append(dialog)
  const $=selector=>dialog.querySelector(selector)
  const file=$('[data-file]'), filter=$('[data-state]'), status=$('[data-status]'), body=$('tbody')
  const kindFilter=$('[data-kind]')
  for(const [id,label] of Object.entries(kinds))kindFilter.append(new Option(label,id))
  const filesById=new Map(files.map(item=>[item.id,item]))
  for(const item of files.filter(f=>f.artifactKind==='spec')){
    const option=document.createElement('option')
    option.value=item.id;option.textContent=item.path||item.id;file.append(option)
  }
  let active=null, previewRequest=null,cursors=[null], index=0, next=null, returnUnit=null
  async function preview(unit,artifact){
    previewRequest?.abort();const controller=previewRequest=new AbortController()
    const panel=$('[data-preview]'), heading=document.createElement('h3'), text=document.createElement('pre')
    heading.textContent=artifact.path+' · L'+unit.startLine+'–'+unit.endLine
    text.style.cssText='white-space:pre-wrap;overflow:auto;max-height:24vh';text.textContent='取得中…'
    const state=document.createElement('p')
    state.textContent='抽出状態 · '+(states[unit.disposition]||unit.disposition)+
      ' · 根拠 '+((unit.anchorRefs||[]).join(' / ')||'未関連')+
      (unit.empty?' · 空の原文単位':'')+(unit.opaque?' · 構造未解析':'')+
      (unit.diagnostics?.length?' · 要確認 '+unit.diagnostics.join(' / '):'')
    panel.replaceChildren(heading,state,text)
    const span=inventorySpan(unit)
    if(!span||!artifact.hash){text.textContent='原文範囲未解決';return}
    const end=Math.min(span.endLine,span.startLine+7)
    try{
      const range=[artifact.id,artifact.hash,span.startLine,span.startColumn,end,end===span.endLine?span.endColumn:1].join('/')
      const response=await request('/api/range/'+range,{signal:controller.signal})
      if(!response.ok)throw Error('原文範囲を取得できません。')
      const data=await response.json()
      if(!controller.signal.aborted)text.textContent=data.text+(end<span.endLine?'\n… 続きは原文へ移動して確認':'')
    }catch(error){if(!controller.signal.aborted)text.textContent=error.message}
  }
  async function page(){
    active?.abort()
    previewRequest?.abort();$('[data-preview]').replaceChildren()
    const controller=new AbortController()
    active=controller
    body.replaceChildren();next=null
    $('[data-prev]').disabled=index===0
    $('[data-next]').disabled=true
    $('[data-page]').textContent=(index+1)+' ページ'
    status.textContent='原文棚卸しを取得中…'
    const query=new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,
      artifact:file.value,limit:'100'})
    if(filter.value)query.set('disposition',filter.value)
    if(kindFilter.value)query.set('kind',kindFilter.value)
    if(cursors[index])query.set('cursor',cursors[index])
    try{
      const response=await request('/api/v1/source-inventory?'+query,{
        signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'取得できませんでした')
      if(controller.signal.aborted)return
      const data=result.data
      if(result.snapshotId!==snapshot.snapshotId||data.artifactId!==file.value)
        throw Error('版が変わりました。画面を再読み込みしてください。')
      next=result.nextCursor
      const counts=Object.entries(data.dispositions).map(([key,n])=>(states[key]||key)+' '+n).join(' / ')
      status.textContent='全 '+data.unitCount+' 単位 · '+counts+' · 要確認 '+data.unprocessed+
        (data.complete?' · 棚卸し完了':' · 未完了')+' · '+data.parserVersion+
        (data.unavailableArtifacts?.length?' · 読取不可の仕様書 '+data.unavailableArtifacts.length:'')
      for(const unit of data.units){
        const row=document.createElement('tr')
        for(const value of [unit.startLine+':'+unit.startColumn+'–'+unit.endLine+':'+unit.endColumn,
          kinds[unit.kind]||unit.kind,(states[unit.disposition]||unit.disposition)+(unit.opaque?' · 構造要確認':''),
          (unit.anchorRefs||[]).join(', ')||'—']){
          const cell=document.createElement('td');cell.textContent=value;row.append(cell)
        }
        const cell=document.createElement('td'), jump=document.createElement('button')
        jump.textContent='原文へ'
        const span=inventorySpan(unit)
        jump.disabled=!span
        const inspect=document.createElement('button');inspect.type='button';inspect.textContent='原文を確認'
        const artifact=filesById.get(data.artifactId)
        inspect.disabled=!span||!artifact?.hash;inspect.onclick=()=>preview(unit,artifact)
        inspect.dataset.inspect=''
        inspect.dataset.unit=unit.id
        inspect.addEventListener('keydown',event=>{
          if(event.isComposing||!['ArrowUp','ArrowDown'].includes(event.key))return
          const rows=[...body.querySelectorAll('button[data-inspect]')]
          const index=rows.indexOf(inspect)+(event.key==='ArrowUp'?-1:1)
          if(rows[index]&&!rows[index].disabled){event.preventDefault();rows[index].focus();rows[index].click()}
        })
        jump.onclick=()=>{
          returnUnit={id:unit.id,artifact:data.artifactId}
          dialog.close()
          window.dispatchEvent(new CustomEvent('sael:source-jump',{
          detail:{artifact:data.artifactId,span,search:true}}))
        }
        cell.append(inspect,jump);row.append(cell);body.append(row)
      }
      if(!body.children.length)status.textContent+=' · このページに該当なし'
      $('[data-next]').disabled=!next
      if(returnUnit&&returnUnit.artifact===file.value){
        const target=[...body.querySelectorAll('[data-unit]')].find(item=>item.dataset.unit===returnUnit.id)
        if(target){target.focus();target.click()}
      }
      returnUnit=null
    }catch(error){
      if(!controller.signal.aborted)status.textContent=error.message
    }
  }
  function reset(){returnUnit=null;cursors=[null];index=0;page()}
  file.onchange=reset
  filter.onchange=()=>{body.replaceChildren();reset()}
  kindFilter.onchange=()=>{body.replaceChildren();reset()}
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{active?.abort();previewRequest?.abort();active=null}
  $('[data-prev]').onclick=()=>{if(index>0){index--;page()}}
  $('[data-next]').onclick=()=>{if(next){cursors[index+1]=next;index++;page()}}
  button.onclick=()=>{dialog.showModal();page()}
}
