// Renders the Core power view model. Values are shown as received; no ordering or defaults are inferred.
const LABEL={unknown:'未定義',notApplicable:'対象外',cycle:'循環',stale:'旧版',current:'現行'}
const ORDER={ordered:'確定',cycle:'循環',unknown:'未判定'}
const text=value=>LABEL[value]||String(value)
function cell(value){
  const td=document.createElement('td')
  td.textContent=text(value)
  if(value==='unknown'||value==='cycle'||value==='stale')td.dataset.status=value
  return td
}
function domainCell(row){
  const td=document.createElement('td')
  td.textContent=row.domainLabel==='unknown'?text('unknown'):'■ '+row.domainLabel
  if(row.colorIndex!==null)td.dataset.domainColor=String(row.colorIndex)
  return td
}
function table(headers,rows,fill,onSelect,name){
  const el=document.createElement('table')
  el.dataset.table=name
  const head=el.createTHead().insertRow()
  for(const h of headers)head.append(Object.assign(document.createElement('th'),{textContent:h}))
  const body=el.createTBody()
  rows.forEach((row,index)=>{
    const tr=body.insertRow()
    tr.dataset.id=row.id
    tr.tabIndex=0
    fill(tr,row,index)
    tr.addEventListener('click',()=>onSelect?.(row))
    tr.addEventListener('keydown',event=>{if(event.key==='Enter')onSelect?.(row)})
  })
  return el
}
const LAYER={spec_intent:'仕様意図',rtl_extraction:'RTL抽出',verification_plan:'検証計画',execution_evidence:'実行証跡',unknown:'未定義'}
function evidenceSection(evidence,onSelect){
  const section=document.createElement('section')
  section.dataset.evidence='layers'
  for(const layer of Object.keys(LAYER)){
    const heading=document.createElement('h4')
    heading.textContent=LAYER[layer]
    const list=document.createElement('ul')
    list.dataset.layer=layer
    for(const item of evidence.filter(e=>e.layer===layer)){
      const li=document.createElement('li')
      li.textContent=item.id+' ('+item.kind+') '+text(item.status)+
        ' · source: '+text(item.source??'unknown')+' · environment: '+text(item.environment??'unknown')
      if(item.anchorRef){
        const jump=document.createElement('button')
        jump.textContent='原文へ'
        jump.disabled=item.status!=='current'||item.windowStatus==='not_applicable'
        jump.onclick=()=>{if(!jump.disabled)onSelect?.({id:item.id,anchor:item.anchorRef})}
        li.append(' ',jump)
      }else li.append(' 原文位置: 未定義')
      list.append(li)
    }
    section.append(heading,list)
  }
  return section
}
export function renderPowerContract(root,view,{onSelect}={}){
  root.replaceChildren()
  const stale=view.evidence.filter(e=>e.status==='stale')
  const note=document.createElement('p')
  note.setAttribute('role','status')
  note.textContent=stale.length?'旧版の証跡 '+stale.length+' 件は現行合格として扱いません。':'版: '+view.snapshotId
  root.append(note,
    table(['domain','状態','電源','clock','reset'],view.states,(tr,r)=>{
      tr.append(domainCell(r),cell(r.id),cell(r.supplyStatus),cell(r.clockPolicy),cell(r.resetPolicy))
    },onSelect,'states'),
    table(['表示順','domain','動作','前提','順序'],view.sequence,(tr,r)=>{
      const order=document.createElement('td')
      order.textContent=ORDER[r.orderStatus]||String(r.orderStatus)
      if(r.orderStatus!=='ordered')order.dataset.status=r.orderStatus
      tr.append(cell(r.orderNumber===null?'-':String(r.orderNumber)),
        domainCell(r),cell(r.action),cell(r.after.join(', ')||'-'),order)
    },onSelect,'sequence'))
  const orderNote=document.createElement('p')
  orderNote.textContent='実行順序の根拠は「前提」欄です。表示順は未指定の順序を確定しません。'
  root.append(orderNote)
  const list=document.createElement('ul')
  for(const d of view.diagnostics){
    const li=document.createElement('li')
    li.textContent=d.rule+': '+d.message
    list.append(li)
  }
  root.append(evidenceSection(view.evidence,onSelect),list)
}

export function setupPowerContract(button,{request,snapshot,onAnchor}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','電力契約')
  dialog.innerHTML='<header><strong>電力契約</strong><button data-close>閉じる</button></header>'+
    '<p role="status" data-status></p><div data-links></div><div data-body></div>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  let active=null
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{active?.abort();active=null}
  button.onclick=async()=>{
    active?.abort()
    const controller=active=new AbortController()
    dialog.showModal()
    $('[data-body]').replaceChildren();$('[data-links]').replaceChildren()
    $('[data-status]').textContent='取得中…'
    try{
      const response=await request('/api/v1/power-contract/view?'+new URLSearchParams({snapshot:snapshot.snapshotId}),
        {signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error(response.status===409?'版を再読込してください':'取得できません')
      const result=await response.json()
      if(controller.signal.aborted)return
      if(result.snapshotId!==snapshot.snapshotId)throw Error('版が一致しません')
      $('[data-status]').textContent=result.data?.status==='available'?'取得済み':'未判定: '+(result.data?.reason||'')
      for(const item of result.data?.items||[]){
        if(item.view?.snapshotId!==snapshot.snapshotId||item.view?.profileId!==snapshot.profileId){
          $('[data-status]').textContent='版またはprofileが一致しません'
          continue
        }
        const section=document.createElement('section')
        const title=document.createElement('h3');title.textContent=item.id;section.append(title)
        $('[data-body]').append(section)
        renderPowerContract(section,item.view,{onSelect:row=>{
          const links=$('[data-links]');links.replaceChildren()
          const anchor=row.anchor||row.anchorRef
          if(!anchor){links.textContent='原文位置: 未定義';return}
          const jump=document.createElement('button');jump.textContent='原文 '+anchor
          jump.onclick=()=>{dialog.close();onAnchor?.(anchor)};links.append(jump)
        }})
      }
    }catch(error){if(!controller.signal.aborted){$('[data-status]').textContent=error.message;$('[data-body]').replaceChildren()}}
  }
}
