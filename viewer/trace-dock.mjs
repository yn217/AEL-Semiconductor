export function setupTraceDock({loadPage,jump,review}){
  const dock=document.getElementById('trace-dock'), body=dock.querySelector('[data-trace-body]')
  const tbody=dock.querySelector('tbody'), detail=dock.querySelector('[data-trace-detail]')
  const filter=dock.querySelector('[data-trace-filter]'), prev=dock.querySelector('[data-trace-prev]')
  const next=dock.querySelector('[data-trace-next]'), toggle=dock.querySelector('[data-trace-toggle]')
  const label={approved:'承認済み',proposed:'候補',stale:'失効',rejected:'却下'}
  let owner=null, offset=0, total=0, controller=null, selected=null, items=[]
  const node=(tag,text)=>{const n=document.createElement(tag);n.textContent=text;return n}
  function inspect(item,index){
    selected=index
    detail.replaceChildren(node('strong',item.trace.id+' · '+(label[item.trace.reviewState]||item.trace.reviewState)),
      node('p',item.owner+' · '+item.ref.role),node('p',item.trace.rationale||'理由は未登録です。'))
    const button=node('button','関連付けをレビュー')
    button.onclick=()=>review(item.trace.id);detail.append(button)
    renderRows()
  }
  function renderRows(){
    tbody.replaceChildren()
    for(const [index,item] of items.entries()){
      const tr=node('tr',''), name=node('td',''), select=node('button',item.trace.id)
      select.setAttribute('aria-pressed',String(index===selected))
      select.onclick=()=>inspect(item,index);name.append(select)
      const loc=node('td',''), go=node('button',item.anchor?.valid?'L'+item.anchor.snapshot.span.startLine:'未解決')
      go.disabled=!item.anchor?.valid;go.onclick=()=>jump(item.anchor,{id:item.owner});loc.append(go)
      tr.append(name,loc,node('td',item.ref.role),node('td',label[item.trace.reviewState]||item.trace.reviewState))
      tbody.append(tr)
    }
    if(!items.length){const tr=node('tr',''), td=node('td','該当する関連付けはありません。')
      td.colSpan=4;tr.append(td);tbody.append(tr)}
    dock.querySelector('[data-trace-count]').textContent=(owner?.id||'')+' · '+total+' 範囲'
    dock.querySelector('[data-trace-page]').textContent=total?(offset+1)+'–'+Math.min(offset+100,total)+' / '+total:'0'
    prev.disabled=offset===0;next.disabled=offset+100>=total
  }
  async function page(start){
    if(!owner||start<0)return
    controller?.abort();controller=new AbortController()
    const signal=controller.signal
    items=[];selected=null;renderRows()
    detail.textContent='関連付けを取得中…'
    prev.disabled=true;next.disabled=true
    try{
      const result=await loadPage(owner.id,start,filter.value,signal)
      if(signal.aborted)return
      offset=start;total=result.total;items=result.items;selected=null
      detail.textContent='関連付けを選択してください。';renderRows()
    }catch(error){if(!signal.aborted)detail.textContent=error.message}
  }
  filter.onchange=()=>page(0)
  prev.onclick=()=>page(offset-100);next.onclick=()=>page(offset+100)
  toggle.onclick=()=>{
    body.hidden=!body.hidden;toggle.setAttribute('aria-expanded',String(!body.hidden))
    toggle.textContent=body.hidden?'展開する':'折り畳む'
    if(!body.hidden)page(0)
    else controller?.abort()
  }
  return requirement=>{
    if(owner?.id===requirement?.id)return
    controller?.abort();owner=requirement;offset=0;total=0;items=[];selected=null
    detail.textContent='関連付けを選択してください。';renderRows()
    if(!body.hidden)page(0)
  }
}
