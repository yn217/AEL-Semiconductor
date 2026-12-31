const GROUPS = [
  ['remaining','残存義務'], ['committed','確定済み結果'], ['staged','未確定出力'],
  ['attempts','Attempt 履歴'], ['checkpoints','Checkpoint'], ['dependencies','依存 Task'],
  ['structuredChecks','構造化出力検証'], ['diagnostics','出力診断'], ['conflicts','競合']
]

export function ledgerGroups(data={}) {
  return GROUPS.map(([key,label])=>{
    const items=Array.isArray(data[key])?data[key]:[]
    return {key,label,items,total:data.detailPages?.[key]?.total??items.length}
  })
}

export function ledgerPage(items,offset=0,size=25) {
  const start=Math.max(0,Math.min(offset,Math.max(0,Math.ceil(items.length/size)-1)*size))
  return {items:items.slice(start,start+size),start,total:items.length,
    previous:start?Math.max(0,start-size):null,next:start+size<items.length?start+size:null}
}

export function ledgerDetail(item) {
  if(typeof item==='string')return item
  const fields=['key','digest','attempt_id','checkpoint_id','task_id','worker','generation','lease_gen',
    'state','created_at','started_at','heartbeat_at','ended_at','sequence','committed_count','remaining_count','scope_digest','input_digest',
    'depends_on','diagnostic_id','kind','existing_digest','attempt','certainty','resolution_state']
  return Object.fromEntries(fields.filter(key=>item?.[key]!=null).map(key=>[key,item[key]]))
}

// Inspect the recorded attempt only. Never display raw output, adapter logs or
// diagnostic evidence text in the queue summary.
export function attemptInspection(data,attemptId) {
  const checks=(data.structuredChecks||[]).filter(c=>c.attempt===attemptId)
  const diagnostics=(data.diagnostics||[]).filter(d=>d.attempt_id===attemptId)
  const fields=(obj,keys)=>Object.fromEntries(keys.filter(k=>obj?.[k]!=null).map(k=>[k,obj[k]]))
  const partial=['committed','staged'].some(key=>(data.detailPages?.[key]?.total??0)>(data[key]?.length??0))
  return {attemptId,partial,committed:(data.committed||[]).filter(r=>r.attempt_id===attemptId).length,
    staged:(data.staged||[]).filter(r=>r.attempt_id===attemptId).length,
    checks:checks.map(c=>({
      counts:fields(c.counts,['expected','accepted','quarantined','missing']),
      semanticReview:c.semanticReview||'UNKNOWN',
      missing:Array.isArray(c.missing)?c.missing.filter(id=>typeof id==='string'):[],
      quarantined:(c.quarantined||[]).map(q=>fields(q,['line','layer','code','obligationId'])),
      diagnostics:(c.diagnostics||[]).map(d=>fields(d,['code','line','obligationId']))
    })),
    diagnostics:diagnostics.map(d=>fields(d,['diagnostic_id','kind','certainty','obligation_key','resolution_state']))}
}

// Every diagnostic remains reachable even when the summary is bounded.
export function inspectionLists(inspection){
  const lists=['missing','quarantined','diagnostics'].map(key=>({
    key,items:inspection.checks.flatMap((check,index)=>check[key].map(value=>({check:index+1,value})))
  }))
  lists.push({key:'attemptDiagnostics',items:inspection.diagnostics.map(value=>({value}))})
  return lists.filter(list=>list.items.length)
}

// Read-only view. Staged output and finished attempts never count as committed results.
export function queueActions(data={}) {
  if(!data.initialized)return []
  const actions=[]
  if(['READY','LEASED','RUNNING','PARTIAL'].includes(data.state))actions.push('pause')
  if(['PAUSED','PARTIAL','RETRY_WAIT','FAILED'].includes(data.state))actions.push('resume')
  if(['PLANNED','READY','LEASED','RUNNING','PAUSE_REQUESTED','PAUSED','PARTIAL','RETRY_WAIT','FAILED','BLOCKED'].includes(data.state))
    actions.push('cancel')
  if(data.state==='CANCEL_REQUESTED')actions.push('confirm-cancel')
  return actions
}

export function queueSummary(data={}) {
  const committed=data.detailPages?.committed?.total??data.committed?.length??0
  const remaining=data.detailPages?.remaining?.total??data.remaining?.length??0
  const attempts=Array.isArray(data.attempts)?data.attempts:[]
  return {committed,remaining,expected:committed+remaining,attempts:data.detailPages?.attempts?.total??attempts.length,
    active:data.activeAttemptCount??attempts.filter(a=>['CREATED','RUNNING','RESULT_STAGED'].includes(a.state)).length}
}

export function renderRunLedger(host,data,task,{onSelectAction}={}) {
  host.replaceChildren()
  const make=(tag,text)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;return n}
  if(!data?.initialized){host.append(make('p','実行台帳は未作成です。'));return}
  const groups=ledgerGroups(data)
  const title=make('p','Task '+task+' · '+(data.state||'不明')+' · generation '+(data.generation??'不明'))
  const counts=queueSummary(data)
  const summary=make('p','期待 '+counts.expected+' · 確定 '+counts.committed+' · 残存 '+counts.remaining+
    ' · Attempt '+counts.attempts+'（実行中 '+counts.active+'）')
  const actions=make('div')
  if(onSelectAction)for(const op of queueActions(data)){
    const labels={pause:'停止要求を準備',resume:'再開を準備',cancel:'取消要求を準備','confirm-cancel':'外部停止の確認を準備'}
    const button=make('button',labels[op])
    button.onclick=()=>onSelectAction(op)
    actions.append(button)
  }
  if(data.state==='PAUSE_REQUESTED')actions.append(make('p','停止要求済みです。実行中の処理が安全な区切りに達するまで再開できません。'))
  if(data.state==='CANCEL_REQUESTED')actions.append(make('p','結果の受付を停止しました。外部処理の停止を確認してから取消を確定してください。'))
  const select=make('select');select.setAttribute('aria-label','台帳の表示対象')
  for(const group of groups){const option=make('option',group.label+' ('+group.total+')')
    option.value=group.key;select.append(option)}
  const list=make('div'), nav=make('nav'), detail=make('pre')
  detail.style.whiteSpace='pre-wrap'
  host.append(title,summary,actions,select,list,nav,detail)
  function show(offset=0) {
    const group=groups.find(g=>g.key===select.value)||groups[0]
    const page=ledgerPage(group.items,offset)
    list.replaceChildren();nav.replaceChildren();detail.textContent=''
    if(group.total>group.items.length)list.append(make('p','先頭 '+group.items.length+' 件を表示中。続きは台帳・checkpoint 詳細から確認できます。'))
    detail._missingNav?.remove();detail._missingNav=null
    for(const item of page.items){
      const label=typeof item==='string'?item:
        [item.key??item.attempt_id??item.attempt??item.checkpoint_id??item.depends_on??item.diagnostic_id??'記録',
          item.state??item.digest??''].filter(Boolean).join(' · ')
      const button=make('button',label)
      button.onclick=()=>{
        detail._missingNav?.remove();detail._missingNav=null
        const attemptId=item?.attempt_id??item?.attempt
        if(!attemptId){detail.textContent=JSON.stringify(ledgerDetail(item),null,2);return}
        const inspection=attemptInspection(data,attemptId)
        const checks=inspection.checks.map(c=>({...c,missing:c.missing.slice(0,25),
          quarantined:c.quarantined.slice(0,25),diagnostics:c.diagnostics.slice(0,25),
          missingTotal:c.missing.length,quarantinedTotal:c.quarantined.length,diagnosticTotal:c.diagnostics.length}))
        detail.textContent=JSON.stringify({...ledgerDetail(item),inspection:{...inspection,checks,
          diagnostics:inspection.diagnostics.slice(0,25),diagnosticTotal:inspection.diagnostics.length}},null,2)
        const lists=inspectionLists(inspection)
        if(lists.some(list=>list.items.length>25)){
          const nav=make('div'),category=make('select'),body=make('div')
          const names={missing:'欠落義務',quarantined:'隔離結果',diagnostics:'構造化診断',attemptDiagnostics:'Attempt 診断'}
          category.setAttribute('aria-label','検証診断の種類')
          for(const list of lists){
            const option=make('option',names[list.key]+' ('+list.items.length+')')
            option.value=list.key;category.append(option)
          }
          function detailPage(offset=0){
            const items=lists.find(list=>list.key===category.value)?.items||[]
            const p=ledgerPage(items,offset),prev=make('button','前へ'),next=make('button','次へ')
            prev.disabled=p.previous===null;next.disabled=p.next===null
            prev.onclick=()=>detailPage(p.previous);next.onclick=()=>detailPage(p.next)
            body.replaceChildren(make('p',(p.start+1)+'–'+(p.start+p.items.length)+' / '+p.total),
              make('pre',p.items.map(item=>JSON.stringify(item)).join('\n')),prev,next)
          }
          category.onchange=()=>detailPage()
          nav.append(category,body);detail.after(nav);detailPage();detail._missingNav=nav
        }
      }
      list.append(button)
    }
    const prev=make('button','前へ'),next=make('button','次へ')
    prev.disabled=page.previous===null;next.disabled=page.next===null
    prev.onclick=()=>show(page.previous);next.onclick=()=>show(page.next)
    nav.append(prev,make('span',(page.total?page.start+1:0)+'–'+(page.start+page.items.length)+' / '+page.total),next)
  }
  select.onchange=()=>show()
  show()
}
