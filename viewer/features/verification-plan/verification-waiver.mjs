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

export function waiverStatus(waiver,{profileId,now,digests,evaluations}){
  if(evaluations)return evaluations[waiver?.id]||'unknown'
  if(waiver?.lifecycle!=='approved')return 'unapproved'
  if(!profileId||waiver.profileId!==profileId)return 'profile_mismatch'
  const at=time(now),expires=time(waiver.expiresAt)
  if(Number.isNaN(at)||Number.isNaN(expires))return 'unknown'
  if(at>=expires)return 'expired'
  const current=digests?.[waiver.targetId]
  if(typeof current!=='string')return 'unknown'
  // Approval and evidence scope require the Core's evaluation.
  return current===waiver.targetDigest?'unknown':'stale'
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
      evidenceRefs:Array.isArray(risk.evidenceRefs)?risk.evidenceRefs:null,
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
    if(row.evidenceRefs)tr.dataset.evidenceRefs=row.evidenceRefs.join(' ')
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

// Rows whose evidence refs include `ref` (evidence/source -> waiver reverse lookup).
export function waiversForRef(rows,ref){
  return (Array.isArray(rows)?rows:[]).filter(row=>row.evidenceRefs?.includes(ref))
}

export function acceptWaiverResponse(data,asked,profileId){
  if(!data||data.snapshotId!==asked)return {ok:false,reason:'snapshot_mismatch'}
  if(profileId&&data.profileId!==profileId)return {ok:false,reason:'profile_mismatch'}
  if(!Array.isArray(data.waivers)||!Array.isArray(data.shortfalls))return {ok:false,reason:'invalid'}
  return {ok:true}
}

const DECISION={approve:'approved',reject:'rejected'}
// Approve/reject go to the existing POST /api/v1/reviews; propose has no Review decision, so it is not sent.
export function reviewRequest(data,waiverId,action,{session='',reason=''}={}){
  const decision=DECISION[action]
  if(!decision)return null
  const review=data.reviews?.[waiverId]
  if(!review||!reason.trim())return null
  return {url:'/api/v1/reviews',init:{method:'POST',
    headers:{'Content-Type':'application/json','X-SAEL-Session':session,'X-SAEL-Confirm':'yes'},
    body:JSON.stringify({expectedSnapshotId:data.snapshotId,profileId:data.profileId,targetId:waiverId,
      targetDigest:review.targetDigest,decision,reason:reason.trim()})}}
}

export function setupVerificationWaivers(button,{request,snapshot,currentSnapshot=()=>snapshot.snapshotId}){
  const dialog=document.createElement('dialog')
  dialog.id='verification-waiver-view';dialog.className='decision-preview';dialog.setAttribute('aria-label','検証除外 (Waiver)')
  dialog.innerHTML='<header><strong>検証除外 (Waiver)</strong><button data-wv-reload>再読込</button><button data-close>閉じる</button></header>'+
    '<p role="status" data-wv-status></p><label>理由 <input data-wv-reason></label><div data-wv-body></div>'
  document.body.append(dialog)
  const status=dialog.querySelector('[data-wv-status]'),body=dialog.querySelector('[data-wv-body]'),
    reason=dialog.querySelector('[data-wv-reason]')
  let active=null
  const load=async()=>{
    active?.abort()
    const controller=active=new AbortController(),asked=currentSnapshot()
    status.textContent='取得中…';dialog.dataset.wvStale='true'
    try{
      const response=await request(`/api/verification-waivers/${asked}`,{signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw new Error(response.status===409?'スナップショットを再読込してください':'取得できません')
      const data=await response.json()
      if(controller.signal.aborted||asked!==currentSnapshot())return
      if(!acceptWaiverResponse(data,asked,snapshot.profileId).ok)throw new Error('版またはprofileが一致しない応答を破棄しました')
      dialog.dataset.wvVersion=data.snapshotId;dialog.dataset.wvStale='false'
      if(!data.evaluations)throw new Error('除外判定の取得結果がありません')
      const result=evaluateWaivers(data.waivers,data.shortfalls,{profileId:data.profileId,now:data.now,digests:data.digests,evaluations:data.evaluations})
      renderWaivers(body,result,{onReview:async(id,action)=>{
        const req=reviewRequest(data,id,action,{session:snapshot.session||'',reason:reason.value})
        if(!req){status.textContent=action==='propose'?'提案は既存Reviewに該当する操作がないため未対応です':'理由を入力してください';return}
        const res=await request(req.url,req.init)
        status.textContent=res.ok?`Reviewに保存しました (${action})。再読込して確認してください`
          :res.status===409?'409 版競合: 再読込してください':'Reviewの保存に失敗しました'
        dialog.dataset.wvLastReview=res.ok?action+':'+id:''
      }})
      for(const tr of body.querySelectorAll('tr[data-waiver]')){
        const info=data.reviews?.[tr.dataset.waiver]
        if(info)tr.dataset.reviewState=info.reviewState
      }
      status.textContent=`取得済み (profile ${data.profileId}) / 対象範囲: 除外対象のみ`
    }catch(error){
      if(error.name!=='AbortError'){status.textContent=error.message;body.replaceChildren()}
    }
  }
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  dialog.querySelector('[data-wv-reload]').onclick=load
  button.onclick=()=>{dialog.showModal();load()}
}
