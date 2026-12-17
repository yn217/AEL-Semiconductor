export function setupTraceDock({loadPage,loadReasons,jump,review}){
  const dock=document.getElementById('trace-dock'), body=dock.querySelector('[data-trace-body]')
  const tbody=dock.querySelector('tbody'), detail=dock.querySelector('[data-trace-detail]')
  const filter=dock.querySelector('[data-trace-filter]'), prev=dock.querySelector('[data-trace-prev]')
  const next=dock.querySelector('[data-trace-next]'), toggle=dock.querySelector('[data-trace-toggle]')
  let owner=null, impact=null, offset=0, targets=[], selected=null, controller=null, reasons=null
  const node=(tag,text)=>{const n=document.createElement(tag);n.textContent=text;return n}
  const state=t=>t.allApproved?'approved':t.anyApproved?'mixed':t.refs?.[0]?.t?.reviewState||'unresolved'
  const label={approved:'承認済み',proposed:'候補',stale:'失効',rejected:'却下',mixed:'混在',unresolved:'未解決'}
  async function inspect(target,start=0){
    reasons?.abort();reasons=new AbortController()
    const signal=reasons.signal
    selected=target.anchor?.id||null
    detail.textContent='根拠を取得中…'
    renderRows()
    try{
      const page=selected?await loadReasons(owner.id,selected,start,signal):
        {items:target.refs||[],total:target.count||0}
      if(signal.aborted)return
      detail.replaceChildren(node('p',selected||'アンカー未解決'))
      for(const {t,ref,node:entity} of page.items){
        const article=node('article','')
        article.append(node('strong',t.id+' · '+(label[t.reviewState]||t.reviewState||'未確認')),
          node('p',(entity?.id||'')+' · '+ref.role),node('p',t.rationale||'理由は未取得です。'))
        const button=node('button','関連付けをレビュー')
        button.disabled=!t.id;button.onclick=()=>review(t.id);article.append(button);detail.append(article)
      }
      if(page.total>20){
        const nav=node('div',''), back=node('button','前の根拠'), forward=node('button','次の根拠')
        back.disabled=start===0;forward.disabled=start+20>=page.total
        back.onclick=()=>inspect(target,start-20);forward.onclick=()=>inspect(target,start+20)
        nav.append(back,node('small',(start+1)+'–'+Math.min(start+20,page.total)+' / '+page.total),forward)
        detail.append(nav)
      }
    }catch(error){if(!signal.aborted)detail.textContent=error.message}
  }
  function renderRows(){
    tbody.replaceChildren()
    const visible=targets.filter(t=>filter.value==='all'||state(t)===filter.value)
    for(const target of visible){
      const tr=node('tr',''), a=target.anchor, refs=target.refs||[], first=refs[0]
      const name=node('td',''), select=node('button',first?.t?.id||a?.id||'未解決')
      select.setAttribute('aria-pressed',String(selected===a?.id))
      select.onclick=()=>inspect(target);name.append(select)
      if(target.count>1)name.append(node('small',' ×'+target.count))
      const loc=node('td',''), go=node('button',a?.valid?'L'+a.snapshot.span.startLine:'未解決')
      go.disabled=!a?.valid;go.onclick=()=>jump(a,owner);loc.append(go)
      tr.append(name,loc,node('td',first?.ref?.role||'—'),node('td',label[state(target)]||state(target)))
      tbody.append(tr)
    }
    if(!visible.length){
      const tr=node('tr',''), td=node('td','表示ページに該当する関連付けはありません。')
      td.colSpan=4;tr.append(td);tbody.append(tr)
    }
    const total=impact?.targetCount??impact?.targets?.length??0
    dock.querySelector('[data-trace-count]').textContent=(owner?.id||'')+' · '+total+' 範囲'
    dock.querySelector('[data-trace-page]').textContent=total?(offset+1)+'–'+Math.min(offset+100,total)+' / '+total:'0'
    prev.disabled=offset===0;next.disabled=offset+100>=total
  }
  async function page(start){
    if(!impact||start<0)return
    controller?.abort();controller=new AbortController()
    const signal=controller.signal, current=impact
    try{
      let rows
      if(current.remoteId){
        const result=await loadPage(current.remoteId,start,signal)
        rows=result.targets
      }else rows=current.targets.slice(start,start+100)
      if(signal.aborted||impact!==current)return
      reasons?.abort()
      offset=start;targets=rows;selected=null
      detail.textContent='関連付けを選択してください。';renderRows()
    }catch(error){if(!signal.aborted)detail.textContent=error.message}
  }
  filter.onchange=renderRows
  prev.onclick=()=>page(offset-100);next.onclick=()=>page(offset+100)
  toggle.onclick=()=>{
    body.hidden=!body.hidden;toggle.setAttribute('aria-expanded',String(!body.hidden))
    toggle.textContent=body.hidden?'展開する':'折り畳む'
  }
  return (requirement,result)=>{
    if(owner?.id===requirement?.id&&impact===result)return
    controller?.abort();reasons?.abort();owner=requirement;impact=result;offset=0;selected=null
    targets=result?.targets?.slice(0,100)||[]
    // A remote result may currently be on a later page in the main link bar.
    if(result?.remoteId&&result.offset){page(0);return}
    detail.textContent='関連付けを選択してください。';renderRows()
  }
}
