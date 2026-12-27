// Core supplies ordering judgments. The Viewer only groups and displays them.
export function orderingItemsForAnchor(data,anchor){
  if(typeof anchor!=='string'||!anchor)return []
  const matches=[]
  for(const item of data?.items||[]){
    for(const [kind,rows] of [['rule',item.orderingRules||[]],['finding',item.result?.findings||[]]]){
      rows.forEach((row,index)=>{
        if((row.sourceAnchors||[]).includes(anchor))matches.push({itemId:item.id,kind,id:index})
      })
    }
  }
  return matches
}

export function renderTransactionOrdering(host,data,{snapshot,profile,onAnchor=()=>{}}){
  const doc=host.ownerDocument
  const el=(tag,text,attrs={})=>{
    const n=doc.createElement(tag);n.textContent=text
    for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v))
    return n
  }
  const anchors=(parent,refs)=>{
    for(const id of new Set(refs||[])){
      if(typeof id!=='string'||!id)continue
      const b=el('button','原文 '+id,{type:'button','data-anchor':id})
      b.onclick=()=>onAnchor(id);parent.append(b)
    }
  }
  const table=(parent,name,headers,rows)=>{
    const t=el('table','',{'data-table':name}),head=el('tr','')
    for(const h of headers)head.append(el('th',h))
    t.append(head)
    for(const cells of rows){const tr=el('tr','');for(const c of cells)tr.append(el('td',c==null?'未判定':String(c)));t.append(tr)}
    parent.append(t)
  }
  host.replaceChildren()
  if(data?.status!=='available'){host.append(el('p','未判定: '+(data?.reason||'')));return}
  for(const item of data.items||[]){
    const section=el('section','',{'data-id':item.id})
    host.append(section);section.append(el('h3',item.id))
    const r=item.result
    if(item.profile!==profile||r?.snapshot!==snapshot||r?.profile!==profile){
      section.append(el('p','版またはprofileが一致しません'));continue
    }
    for(const instance of r.instances||[]){
      const lane=el('article','',{'data-transaction':instance.transactionKey})
      lane.append(el('strong',instance.transactionKey+' · '+instance.status))
      for(const seq of instance.events||[]){
        const event=(r.timeline?.[instance.id]||[]).find(e=>e.seq===seq)
        const marker=el('span',[seq,event?.kind??'?'].join(' · '))
        lane.append(marker)
      }
      section.append(lane)
    }
    section.append(el('p','未完了: '+((r.outstandingSet||[]).join(', ')||'なし')))
    table(section,'outstanding',['時点','件数','確定'],(r.outstanding||[]).map(s=>[s.seq,s.count,s.known?'はい':'未判定']))
    const rules=el('section','',{'data-rules':''});rules.append(el('h4','順序規則'))
    for(const [index,rule] of (item.orderingRules||[]).entries()){
      const row=el('p',JSON.stringify(rule),{'data-ordering-kind':'rule','data-ordering-index':index})
      anchors(row,rule.sourceAnchors);rules.append(row)
    }
    section.append(rules)
    const findings=el('section','',{'data-findings':''});findings.append(el('h4','順序判定'))
    for(const [index,f] of (r.findings||[]).entries()){
      const row=el('p',f.kind+' · '+(f.reason||''),{'data-ordering-kind':'finding','data-ordering-index':index})
      anchors(row,f.sourceAnchors);findings.append(row)
    }
    section.append(findings)
    const comparison=item.comparison||{}
    table(section,'comparison',['scoreboard/monitor','結果'],[
      ['状態',comparison.state],['一致',JSON.stringify(comparison.match||[])],
      ['Coreのみ',JSON.stringify(comparison.coreOnly||[])],['報告のみ',JSON.stringify(comparison.reportOnly||[])]])
  }
}

export function setupTransactionOrdering(button,{request,snapshot,onAnchor}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview';dialog.setAttribute('aria-label','Transaction Ordering')
  dialog.innerHTML='<header><strong>Transaction Ordering</strong><button data-close>閉じる</button></header>'+
    '<p role="status" data-status></p><div data-body></div>'
  document.body.append(dialog)
  const q=s=>dialog.querySelector(s)
  let active=null,currentData=null,lastAnchor=null
  const reveal=id=>{
    const matches=orderingItemsForAnchor(currentData,id)
    for(const row of dialog.querySelectorAll('[data-ordering-kind]')){
      const item=row.closest('[data-id]')?.dataset.id
      const selected=matches.some(m=>m.itemId===item&&m.kind===row.dataset.orderingKind&&String(m.id)===row.dataset.orderingIndex)
      row.setAttribute('aria-current',String(selected))
      if(selected)row.scrollIntoView({block:'nearest'})
    }
  }
  window.addEventListener('sael:anchor-jump',event=>{
    lastAnchor=event.detail?.id
    if(dialog.open)reveal(lastAnchor)
  })
  q('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{active?.abort();active=null}
  button.onclick=async()=>{
    active?.abort();const controller=active=new AbortController()
    dialog.showModal();q('[data-body]').replaceChildren();q('[data-status]').textContent='取得中…'
    try{
      const response=await request('/api/v1/transaction-ordering/view?'+new URLSearchParams({snapshot:snapshot.snapshotId}),
        {signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error(response.status===409?'版を再読込してください':'取得できません')
      const result=await response.json()
      if(controller.signal.aborted)return
      if(result.snapshotId!==snapshot.snapshotId||result.profileId!==snapshot.profileId)throw Error('版またはprofileが一致しません')
      q('[data-status]').textContent=''
      currentData=result.data
      renderTransactionOrdering(q('[data-body]'),currentData,{snapshot:snapshot.snapshotId,profile:snapshot.profileId,
        onAnchor:id=>{lastAnchor=id;dialog.close();onAnchor?.(id)}})
      if(lastAnchor){reveal(lastAnchor);lastAnchor=null}
    }catch(error){if(!controller.signal.aborted)q('[data-status]').textContent=error.message}
  }
}
