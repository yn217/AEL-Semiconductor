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
export function renderRunLedger(host,data,task) {
  host.replaceChildren()
  const make=(tag,text)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;return n}
  if(!data?.initialized){host.append(make('p','実行台帳は未作成です。'));return}
  const groups=ledgerGroups(data)
  const title=make('p','Task '+task+' · '+(data.state||'不明')+' · generation '+(data.generation??'不明'))
  const select=make('select');select.setAttribute('aria-label','台帳の表示対象')
  for(const group of groups){const option=make('option',group.label+' ('+group.items.length+')')
    option.value=group.key;select.append(option)}
  const list=make('div'), nav=make('nav'), detail=make('pre')
  detail.style.whiteSpace='pre-wrap'
  host.append(title,select,list,nav,detail)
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
