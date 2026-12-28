// Build an editor from the snapshot-bound source map. No source writes or automatic review submission.
export function encodeSpecDraft(draft,profileId){
  if(typeof profileId!=='string'||!profileId)throw Error('Profile が不明です')
  return {format:'sael-spec-draft-1',profileId,draft:structuredClone(draft)}
}
export function decodeSpecDraft(saved,profileId){
  if(!profileId||saved?.format!=='sael-spec-draft-1'||saved.profileId!==profileId||!saved.draft)
    throw Error('Draft の profile を確認できません')
  return saved.draft
}

export async function createSpecEditorDetail({snapshot,artifactId,request=fetch,
  currentSnapshot=()=>snapshot.snapshotId,currentProfile=()=>snapshot.profileId,
  requestReplacement=(text)=>globalThis.prompt?.('置換候補',text),edit=false}){
  const snapshotId=snapshot.snapshotId, profileId=snapshot.profileId
  const current=()=>currentSnapshot()===snapshotId&&currentProfile()===profileId
  const read=async()=>{
    const response=await request(`/api/spec-editor/${encodeURIComponent(snapshotId)}/${encodeURIComponent(artifactId)}`,
      {headers:{'X-SAEL-Session':snapshot.session||''}})
    if(response.status===409)return null
    if(!response.ok)throw Error('仕様原文の編集用データを取得できません')
    const p=await response.json()
    if(!current()||p.snapshotId!==snapshotId||p.profileId!==profileId||p.artifactId!==artifactId)return null
    if(typeof p.sourceText!=='string'||!Array.isArray(p.elements)||!/^[a-f0-9]{64}$/.test(p.baseDigest))
      throw Error('仕様原文の編集用データが不正です')
    return p
  }
  const payload=await read()
  if(!payload)throw Error('仕様原文の版が変わりました。再読込してください')
  const elements=payload.elements
  const check=async draft=>{
    if(!draft||draft.artifactId!==artifactId||!Array.isArray(draft.operations)||
      !draft.operations.length||draft.operations.length>1000)return {ok:false,diagnostics:['Draft の対象または編集内容が不正です']}
    const fresh=await read()
    if(!fresh||fresh.baseDigest!==payload.baseDigest||draft.baseSnapshotId!==snapshotId||draft.baseDigest!==payload.baseDigest)
      return {status:409,...(fresh&&fresh.baseDigest!==payload.baseDigest?{currentText:fresh.sourceText,currentDigest:fresh.baseDigest}:{})}
    const anchors=new Map(fresh.elements.map(e=>[e.sourceMap?.anchorRef,e.sourceMap]))
    const diagnostics=[], ranges=[], ids=new Set()
    for(const op of draft.operations||[]){
      const map=anchors.get(op?.targetAnchorRef), r=op?.range
      if(!op||typeof op.id!=='string'||!/^draft:.+/.test(op.id)||ids.has(op.id)||
        !['replace_span','insert_before','insert_after','delete_span'].includes(op.kind)||
        !map?.resolved||!r||r.start!==map.byteSpan.start||r.end!==map.byteSpan.end||op.expectedOldDigest!==map.digest||
        (op.kind==='delete_span'?'replacement' in op:typeof op.replacement!=='string')){
        diagnostics.push('原文アンカーまたは編集範囲を確認できません');continue
      }
      ids.add(op.id)
      if(ranges.some(x=>r.start<x.end&&x.start<r.end))diagnostics.push('編集範囲が重複しています')
      ranges.push(r)
    }
    return {ok:diagnostics.length===0,diagnostics}
  }
  check.profileId=profileId
  const newOp=element=>{
    const replacement=requestReplacement(element.text)
    if(typeof replacement!=='string')return null
    return {kind:'replace_span',replacement,range:element.sourceMap.byteSpan}
  }
  const structure=elements.map(e=>({...e,text:[e.id,...(e.affectedEntityRefs||[])].join(' · ')+'\n'+e.text}))
  return {draftId:'draft:'+crypto.randomUUID(),artifactId,snapshotId,profileId,baseDigest:payload.baseDigest,
    elements,views:{markdown:elements,structure},sourceText:payload.sourceText,impact:payload.impact,edit,check,newOp}
}
