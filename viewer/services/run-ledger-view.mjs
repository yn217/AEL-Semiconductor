const GROUPS = [
  ['remaining','残存義務'], ['committed','確定済み結果'], ['staged','未確定出力'],
  ['attempts','Attempt 履歴'], ['checkpoints','Checkpoint'], ['dependencies','依存 Task'],
  ['diagnostics','出力診断'], ['conflicts','競合']
]

export function ledgerGroups(data={}) {
  return GROUPS.map(([key,label])=>({key,label,items:Array.isArray(data[key])?data[key]:[]}))
}

export function ledgerPage(items,offset=0,size=25) {
  const start=Math.max(0,Math.min(offset,Math.max(0,Math.ceil(items.length/size)-1)*size))
  return {items:items.slice(start,start+size),start,total:items.length,
    previous:start?Math.max(0,start-size):null,next:start+size<items.length?start+size:null}
}

export function ledgerDetail(item) {
  if(typeof item==='string')return item
  const fields=['key','digest','attempt_id','checkpoint_id','task_id','worker','generation','lease_gen',
    'state','sequence','committed_count','remaining_count','scope_digest','input_digest',
    'depends_on','diagnostic_id','kind','existing_digest']
  return Object.fromEntries(fields.filter(key=>item?.[key]!=null).map(key=>[key,item[key]]))
}

// Read-only view. Staged output and finished attempts never count as committed results.
export function queueActions(data={}) {
  if(!data.initialized)return []
  const actions=[]
  if(['READY','LEASED','RUNNING','PARTIAL'].includes(data.state))actions.push('pause')
  if(['PAUSED','PARTIAL','RETRY_WAIT','FAILED'].includes(data.state))actions.push('resume')
  return actions
}

export function queueSummary(data={}) {
  const committed=data.committed?.length??0, remaining=data.remaining?.length??0
  const attempts=Array.isArray(data.attempts)?data.attempts:[]
  return {committed,remaining,expected:committed+remaining,attempts:attempts.length,
    active:attempts.filter(a=>['CREATED','RUNNING','RESULT_STAGED'].includes(a.state)).length}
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
    const button=make('button',op==='pause'?'停止要求を準備':'再開を準備')
    button.onclick=()=>onSelectAction(op)
    actions.append(button)
  }
  if(data.state==='PAUSE_REQUESTED')actions.append(make('p','停止要求済みです。実行中の処理が安全な区切りに達するまで再開できません。'))
  const select=make('select');select.setAttribute('aria-label','台帳の表示対象')
  for(const group of groups){const option=make('option',group.label+' ('+group.items.length+')')
    option.value=group.key;select.append(option)}
  const list=make('div'), nav=make('nav'), detail=make('pre')
  detail.style.whiteSpace='pre-wrap'
  host.append(title,summary,actions,select,list,nav,detail)
  function show(offset=0) {
    const group=groups.find(g=>g.key===select.value)||groups[0]
    const page=ledgerPage(group.items,offset)
    list.replaceChildren();nav.replaceChildren();detail.textContent=''
    for(const item of page.items){
      const label=typeof item==='string'?item:
        [item.key??item.attempt_id??item.checkpoint_id??item.depends_on??item.diagnostic_id??'記録',
          item.state??item.digest??''].filter(Boolean).join(' · ')
      const button=make('button',label)
      button.onclick=()=>{detail.textContent=JSON.stringify(ledgerDetail(item),null,2)}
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
