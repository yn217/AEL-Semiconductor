// Read-only waiver view (docs/65 9.3). Waiver records follow schemas/record.schema.json; the
// optional RiskRecord (category, impact, recheckConditions, approver) is read from `extensions.risk`.
// Anything not stated is shown as unknown, never inferred.
const CATEGORIES=['not_applicable','unreachable','known_defect','tool_limitation']
const LABEL={
  effective:'有効',expired:'期限切れ',stale:'stale(対象変更)',profile_mismatch:'profile不一致',
  unapproved:'未承認',unknown:'未判定'}
const time=value=>{
  if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$/.test(value))return NaN
  return Date.parse(value)
}

export function waiverStatus(waiver,{profileId,now,digests}){
  if(waiver?.lifecycle!=='approved')return 'unapproved'
  if(!profileId||waiver.profileId!==profileId)return 'profile_mismatch'
  const at=time(now),expires=time(waiver.expiresAt)
  if(Number.isNaN(at)||Number.isNaN(expires))return 'unknown'
  if(at>=expires)return 'expired'
  const current=digests?.[waiver.targetId]
  if(typeof current!=='string')return 'unknown'
  return current===waiver.targetDigest?'effective':'stale'
}

// `shortfalls` are the pre-exclusion items [{id}]. Only an effective, approved not_applicable waiver
// removes an item from the denominator; known defects stay failed with risk accepted in its own column.
export function evaluateWaivers(waivers,shortfalls,context){
  const rows=(Array.isArray(waivers)?waivers:[]).map(waiver=>{
    const risk=waiver.extensions?.risk||{}
    const status=waiverStatus(waiver,context)
    const category=CATEGORIES.includes(risk.category)?risk.category:null
    return {id:waiver.id,targetId:waiver.targetId,status,category,
      excludes:status==='effective'&&category==='not_applicable',
      riskAccepted:status==='effective'&&category==='known_defect',
      reason:waiver.reason||null,approver:waiver.reviewer||null,expiresAt:waiver.expiresAt||null,
      impact:risk.impact??null,recheckConditions:risk.recheckConditions??null,
      restored:status==='expired'||status==='stale'}
  })
  const excluded=new Set(rows.filter(row=>row.excludes).map(row=>row.targetId))
  const items=Array.isArray(shortfalls)?shortfalls:[]
  const after=items.filter(item=>!excluded.has(item.id))
  const restored=new Set(rows.filter(row=>row.restored).map(row=>row.targetId))
  return {before:items.length,after:after.length,
    restoredIds:items.filter(item=>restored.has(item.id)&&!excluded.has(item.id)).map(item=>item.id),
    rows}
}

// `onReview(waiverId,action)` hands propose/approve/reject to the existing Review flow.
export function renderWaivers(host,result,{onReview}={}){
  const doc=host.ownerDocument
  const summary=doc.createElement('p')
  summary.dataset.waiverCounts=''
  summary.textContent='除外前 '+result.before+' 件 / 除外後 '+result.after+' 件'
  const table=doc.createElement('table')
  table.setAttribute('aria-label','検証除外')
  const head=doc.createElement('tr')
  for(const name of ['Waiver','対象','状態','根拠','影響','承認者','期限','再確認条件','操作']){
    const cell=doc.createElement('th');cell.textContent=name;head.append(cell)
  }
  table.append(head)
  for(const row of result.rows){
    const tr=doc.createElement('tr')
    tr.dataset.waiver=row.id;tr.dataset.status=row.status
    const missing='未記載'
    const cells=[row.id,row.targetId,LABEL[row.status]+(row.restored?' · 元の不足を復活表示':'')+
      (row.riskAccepted?' · リスク受容(FAILのまま)':''),
      row.reason||missing,row.impact||missing,row.approver||missing,row.expiresAt||missing,
      row.recheckConditions||missing]
    for(const text of cells){const td=doc.createElement('td');td.textContent=text;tr.append(td)}
    const actions=doc.createElement('td')
    for(const [action,text] of [['propose','提案'],['approve','承認'],['reject','却下']]){
      const button=doc.createElement('button');button.type='button';button.textContent=text
      button.dataset.waiverAction=action
      button.onclick=()=>onReview?.(row.id,action)
      actions.append(button)
    }
    tr.append(actions);table.append(tr)
  }
  host.replaceChildren(summary,table)
  if(result.restoredIds.length){
    const note=doc.createElement('p');note.setAttribute('role','alert')
    note.textContent='復活した不足: '+result.restoredIds.join(', ')
    host.append(note)
  }
}
