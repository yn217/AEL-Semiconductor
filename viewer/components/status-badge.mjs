// Status labels always accompany their visual encoding.
const styles={
  APPROVED:['✓','approved'],PASS:['✓','pass'],REJECTED:['✗','failed'],FAIL:['✗','failed'],
  STALE:['!','warning'],DEFERRED:['◷','warning'],DECISION_PROPOSED:['◇','candidate'],
  PENDING:['○','pending'],UNKNOWN:['?','pending'],NOT_RUN:['–','pending'],
  NOT_APPLICABLE:['∅','pending'],PARTIAL:['◐','warning'],LOADING:['◷','pending'],
  PERMISSION_DENIED:['⊘','warning'],AI_CANDIDATE:['◇','candidate'],REGISTERED:['●','pending'],
  ON_HOLD:['◷','warning'],REVISION_REQUESTED:['!','warning'],PROPOSED:['◇','candidate'],
  REPROPOSED:['◇','candidate'],CANDIDATE:['◇','candidate'],UNREVIEWED:['○','pending'],
  RUNNING:['◷','pending'],CANCELLED:['⊘','pending'],ERROR:['✗','failed']
}
export const statusAxes=Object.freeze([
  ['spec_definition','仕様定義'],['rtl_mapping','RTL対応'],['semantic_match','意味一致'],
  ['verification_plan','検証計画'],['checker','checker'],['execution','実行'],['result','結果'],
  ['evidence_freshness','証跡鮮度'],['human_approval','人間承認']
])
export function statusBadge(doc,state){
  // Review APIs use lowercase states while other workbenches use uppercase.
  const label=typeof state==='string'&&state?state.toUpperCase():'UNKNOWN'
  const [symbol,kind]=Object.hasOwn(styles,label)?styles[label]:['?','pending']
  const badge=doc.createElement('span')
  badge.className='status-badge status-'+kind
  badge.textContent=symbol+' '+label
  return badge
}

// Each axis is presented separately, including missing values.
export function statusAxisList(doc,values={}){
  const list=doc.createElement('dl')
  list.className='status-axis-list'
  for(const [key,label] of statusAxes){
    const term=doc.createElement('dt'), value=doc.createElement('dd')
    term.textContent=label
    value.append(statusBadge(doc,values[key]||'UNKNOWN'))
    list.append(term,value)
  }
  return list
}

// A trace approval establishes a mapping only. All other axes require their
// own evidence and remain unknown in this lightweight requirement projection.
export function requirementStatusAxes(requirement,impact,patterns=[]){
  return {
    spec_definition:typeof requirement?.statement==='string'&&requirement.statement.trim()?'REGISTERED':'UNKNOWN',
    rtl_mapping:impact?.followAnchor?'APPROVED':impact?.previewAnchor?'DECISION_PROPOSED':'UNKNOWN',
    semantic_match:'UNKNOWN',verification_plan:patterns.length?'REGISTERED':'UNKNOWN',checker:'UNKNOWN',execution:'UNKNOWN',
    result:'UNKNOWN',evidence_freshness:'UNKNOWN',human_approval:'UNKNOWN'
  }
}
