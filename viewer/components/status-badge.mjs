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
const labels={
  APPROVED:'承認済み',PASS:'合格',REJECTED:'却下',FAIL:'不合格',STALE:'失効',
  DEFERRED:'保留',DECISION_PROPOSED:'判断候補',PENDING:'未判断',UNKNOWN:'未確認',
  NOT_RUN:'未実行',NOT_APPLICABLE:'対象外',PARTIAL:'一部取得',LOADING:'取得中',
  PERMISSION_DENIED:'権限なし',AI_CANDIDATE:'AI候補',REGISTERED:'登録済み',
  ON_HOLD:'保留',REVISION_REQUESTED:'修正依頼',PROPOSED:'提案',REPROPOSED:'再提案',
  CANDIDATE:'候補',UNREVIEWED:'未レビュー',RUNNING:'実行中',CANCELLED:'取消',ERROR:'エラー'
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
  badge.dataset.state=label
  badge.textContent=symbol+' '+(Object.hasOwn(labels,label)?labels[label]+' ('+label+')':label)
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
