// Presentation only: verdicts come from the Core result (transaction_ordering.analyze).
export function orderingView(result, expected){
  if(!result)return {state:'unknown',rows:[],open:[],findings:[]}
  const stale=expected&&(expected.snapshot!==result.snapshot||expected.profile!==result.profile)
  const rows=Object.entries(result.timeline||{}).map(([id,events])=>({id,events}))
  return {
    state:stale?'stale':(result.findings||[]).some(f=>f.kind==='unknown')?'unknown':'ok',
    rows,
    open:result.outstandingSet||[],
    findings:result.findings||[]
  }
}

const STATE={ok:'確認済み(構造判定)',unknown:'未判定',stale:'旧版/別profile'}
export function renderOrdering(root,item,expected,onJump){
  const view=orderingView(item.result,expected)
  const cmp=item.comparison||{state:'unknown',match:[],coreOnly:[],reportOnly:[]}
  const add=(tag,text,parent=root)=>{const el=document.createElement(tag);el.textContent=text;parent.append(el);return el}
  root.replaceChildren()
  const status=add('p','状態: '+STATE[view.state]);status.setAttribute('role','status');status.dataset.state=view.state
  if(view.state==='stale')return
  const rules=add('ul','');rules.dataset.table='rules'
  for(const r of item.orderingRules||[]){
    const exceptions=r.exceptions===undefined?'例外の記載なし(未判定)':r.exceptions.length?'例外あり(未判定)':'例外なし'
    add('li',r.scope+': '+r.relation+' / '+exceptions,rules)
  }
  const timeline=add('ul','');timeline.dataset.table='timeline'
  const select=(id,anchor)=>{root.dataset.selected=JSON.stringify({id,anchor:anchor??null,snapshot:expected?.snapshot??null,profile:expected?.profile??null})}
  for(const r of view.rows){const li=add('li',r.id+': '+r.events.map(e=>e.kind+'@'+e.seq).join(' → '),timeline);li.dataset.id=r.id;li.onclick=()=>select(r.id)}
  const open=add('p','未完了: '+(view.open.join(', ')||'なし'));open.dataset.table='open'
  const findings=add('ul','');findings.dataset.table='findings'
  for(const f of view.findings){const li=add('li',f.kind+(f.id?' ['+f.id+']':'')+': '+f.reason,findings);if(f.kind==='unknown')li.dataset.status='unknown'
    for(const a of f.sourceAnchors||[]){
      const b=add('button','原文へ: '+a.file+':'+a.line,li);b.type='button';b.dataset.anchorFile=a.file;b.dataset.anchorLine=String(a.line)
      b.onclick=()=>{select(f.id,a);onJump&&onJump(a)}
    }}
  const compare=add('p',cmp.state==='unknown'?'比較: 未判定(monitor/scoreboard報告なし)':
    '比較: 一致 '+cmp.match.length+' / Coreのみ '+cmp.coreOnly.length+' / 報告のみ '+cmp.reportOnly.length)
  compare.dataset.table='compare';compare.dataset.state=cmp.state
}

