// Status labels always accompany their visual encoding.
const styles={
  APPROVED:['✓','approved'],PASS:['✓','approved'],REJECTED:['✗','failed'],FAIL:['✗','failed'],
  STALE:['!','warning'],DEFERRED:['◷','warning'],DECISION_PROPOSED:['◇','candidate'],
  PENDING:['○','pending'],UNKNOWN:['?','pending']
}
export function statusBadge(doc,state){
  const [symbol,kind]=styles[state]||['·','pending']
  const badge=doc.createElement('span')
  badge.className='status-badge status-'+kind
  badge.textContent=symbol+' '+String(state||'UNKNOWN')
  return badge
}
