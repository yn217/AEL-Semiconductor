const LABEL={pass:'合格',fail:'不合格',incomplete:'未完了',NA:'対象外'}

// Color is never the only cue: status text and a data attribute are always present.
export function renderGateTable(rows,{onSelect}={}){
  const table=document.createElement('table')
  table.setAttribute('aria-label','Signoff gate表')
  table.innerHTML='<thead><tr><th>IP</th><th>profile</th><th>gate</th><th>状態</th><th>分子/分母</th>'+
    '<th>未達</th><th>根拠</th><th>責任者</th><th>リスク</th></tr></thead>'
  const body=document.createElement('tbody')
  for(const r of rows){
    const tr=document.createElement('tr')
    tr.dataset.gate=r.gateRef;tr.dataset.status=r.status;tr.tabIndex=0
    const cells=[r.ip,r.profile,r.gateRef,LABEL[r.status]||'unknown',r.ratio,
      r.unmet.join(', '),r.evidenceRefs.join(', '),r.ownerRef,r.riskRefs.join(', ')]
    for(const c of cells){const td=document.createElement('td');td.textContent=c||'未設定';tr.append(td)}
    tr.onclick=()=>onSelect?.(r.gateRef)
    body.append(tr)
  }
  table.append(body)
  return table
}
