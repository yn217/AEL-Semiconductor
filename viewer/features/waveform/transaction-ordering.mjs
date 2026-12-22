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

// Compare Core findings with monitor/scoreboard reports by finding kind per ID.
export function compareReports(result, report){
  const key=f=>`${f.id}:${f.kind}`
  const core=new Set((result?.findings||[]).filter(f=>f.kind!=='unknown').map(key))
  if(!report)return {match:[],coreOnly:[...core],reportOnly:[],state:'unknown'}
  const other=new Set(report.map(key))
  return {
    match:[...core].filter(k=>other.has(k)),
    coreOnly:[...core].filter(k=>!other.has(k)),
    reportOnly:[...other].filter(k=>!core.has(k)),
    state:'compared'
  }
}
