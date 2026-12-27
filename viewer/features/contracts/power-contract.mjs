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
  root.append(list)
}
