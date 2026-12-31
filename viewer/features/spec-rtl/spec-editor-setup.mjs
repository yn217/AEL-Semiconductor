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
  requestReplacement=(text)=>globalThis.prompt?.('置換候補',text),edit=false,signal}){
  const snapshotId=snapshot.snapshotId, profileId=snapshot.profileId
  const current=()=>currentSnapshot()===snapshotId&&currentProfile()===profileId
  const read=async(identityOnly=false,requestSignal)=>{
    if(!current())return null
    const response=await request(`/api/spec-editor/${encodeURIComponent(snapshotId)}/${encodeURIComponent(artifactId)}`+(identityOnly?'?identity=1':''),
      {headers:{'X-SAEL-Session':snapshot.session||''},signal:requestSignal})
    if(response.status===409)return null
    if(!response.ok)throw Error('仕様原文の編集用データを取得できません')
    const p=await response.json()
    if(!current()||p.snapshotId!==snapshotId||p.profileId!==profileId||p.artifactId!==artifactId)return null
    if((!identityOnly&&(typeof p.sourceText!=='string'||!Array.isArray(p.elements)))||!/^[a-f0-9]{64}$/.test(p.baseDigest))
      throw Error('仕様原文の編集用データが不正です')
    return p
  }
  const readWindow=async (params,requestSignal)=>{
    const response=await request(`/api/spec-editor-window/${encodeURIComponent(snapshotId)}/${encodeURIComponent(artifactId)}?`+
      new URLSearchParams(params),{headers:{'X-SAEL-Session':snapshot.session||''},signal:requestSignal})
    if(response.status===409)return null
    if(!response.ok)throw Error('仕様原文の範囲を取得できません')
    const p=await response.json()
    if(!current()||p.snapshotId!==snapshotId||p.profileId!==profileId||p.artifactId!==artifactId)return null
    if(!/^[a-f0-9]{64}$/.test(p.baseDigest)||!Array.isArray(p.elements))
      throw Error('仕様原文の範囲が不正です')
    return p
  }
  const payload=await read(false,signal)||await readWindow({start:'1'},signal)
  if(!payload)throw Error('仕様原文の版が変わりました。再読込してください')
  const windowed=!!payload.window
  const elements=payload.elements
  const anchors=new Map(elements.map(e=>[e.sourceMap?.anchorRef,e.sourceMap]))
  const checkCore=async(draft,local,requestSignal)=>{
    if(!local.ok)return local
    const response=await request('/api/v1/spec-editor/validate',{method:'POST',signal:requestSignal,
      headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
      body:JSON.stringify({snapshotId,profileId,draft})})
    if(response.status===409)return {status:409}
    if(!response.ok)throw Error('Draft の原文検査を実行できません')
    const result=await response.json()
    return {ok:result.state==='valid',diagnostics:(result.diagnostics||[]).map(d=>d.message||d.code)}
  }
  const check=async (draft,{signal:requestSignal}={})=>{
    if(!draft||draft.artifactId!==artifactId||!Array.isArray(draft.operations)||
      !draft.operations.length||draft.operations.length>1000)return {ok:false,diagnostics:['Draft の対象または編集内容が不正です']}
    let fresh
    if(windowed){
      const ids=[...new Set(draft.operations.map(op=>op?.targetAnchorRef))]
      if(ids.some(id=>typeof id!=='string'||!/^[A-Za-z0-9_:.\-]{1,160}$/.test(id)))
        return {ok:false,diagnostics:['原文アンカーが不正です']}
      const maps=new Map()
      for(let i=0;i<ids.length;i+=32){
        fresh=await readWindow({anchors:ids.slice(i,i+32).join(',')},requestSignal)
        if(!fresh||fresh.baseDigest!==payload.baseDigest)return {status:409}
        for(const e of fresh.elements)maps.set(e.sourceMap?.anchorRef,e.sourceMap)
      }
      return checkCore(draft,validateMaps(draft,maps),requestSignal)
    }
    fresh=await read(true,requestSignal)
    if(!fresh||fresh.baseDigest!==payload.baseDigest||draft.baseSnapshotId!==snapshotId||draft.baseDigest!==payload.baseDigest){
      const current=await read(false,requestSignal)
      return {status:409,...(current?{currentText:current.sourceText,currentDigest:current.baseDigest}:{})}
    }
    return checkCore(draft,validateMaps(draft,anchors),requestSignal)
  }
  function validateMaps(draft,anchors){
    // The source digest and immutable snapshot bind the original anchor map.
    if(draft.baseSnapshotId!==snapshotId||draft.baseDigest!==payload.baseDigest)return {status:409}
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
      ranges.push(r)
    }
    ranges.sort((a,b)=>a.start-b.start||a.end-b.end)
    for(let i=1,end=ranges[0]?.end??0;i<ranges.length;i++){
      if(ranges[i].start<end)diagnostics.push('編集範囲が重複しています')
      end=Math.max(end,ranges[i].end)
    }
    return {ok:diagnostics.length===0,diagnostics}
  }
  check.profileId=profileId
  // Build a candidate against this snapshot only when every original anchor
  // still resolves to exactly the same content. Never relocate by text alone.
  check.prepareRebase=async(saved,requestSignal)=>{
    if(!current()||saved?.artifactId!==artifactId||!Array.isArray(saved.operations)||
      !saved.operations.length||saved.operations.length>1000)throw Error('Draft の対象を確認できません')
    const ids=[...new Set(saved.operations.map(op=>op?.targetAnchorRef))]
    if(ids.some(id=>typeof id!=='string'||!/^[A-Za-z0-9_:.\-]{1,160}$/.test(id)))
      throw Error('Draft のアンカーが不正です')
    const maps=new Map(anchors)
    if(windowed)for(let i=0;i<ids.length;i+=32){
      const page=await readWindow({anchors:ids.slice(i,i+32).join(',')},requestSignal)
      if(!page||page.baseDigest!==payload.baseDigest)throw Error('原文の版が変わりました')
      for(const e of page.elements)maps.set(e.sourceMap?.anchorRef,e.sourceMap)
    }
    const operations=saved.operations.map(op=>{
      const map=maps.get(op.targetAnchorRef)
      if(!map?.resolved||!map.byteSpan||map.digest!==op.expectedOldDigest)
        throw Error('変更されたアンカーは自動で移動できません: '+op.targetAnchorRef)
      return {...op,range:{...map.byteSpan},expectedOldDigest:map.digest}
    })
    const candidate={...saved,baseSnapshotId:snapshotId,baseDigest:payload.baseDigest,operations}
    const result=await check(candidate,{signal:requestSignal})
    if(!result.ok||result.diagnostics?.length)throw Error('再適用候補のアンカー検査に失敗しました')
    return candidate
  }
  const newOp=element=>{
    const replacement=requestReplacement(element.text)
    if(typeof replacement!=='string')return null
    return {kind:'replace_span',replacement,range:element.sourceMap.byteSpan}
  }
  const structure=elements.map(e=>({...e,text:[e.id,...(e.affectedEntityRefs||[])].join(' · ')+'\n'+e.text}))
  return {draftId:'draft:'+crypto.randomUUID(),artifactId,snapshotId,profileId,baseDigest:payload.baseDigest,
    elements,views:{markdown:elements,structure},sourceText:payload.sourceText,impact:payload.impact,edit,check,newOp,
    window:payload.window,loadWindow:windowed?async (start,offset=0,focus=null,requestSignal)=>{
      const result=await readWindow(focus?{focus}:{start:String(start),offset:String(offset)},requestSignal)
      if(!result||result.baseDigest!==payload.baseDigest)throw Error('原文の版が変わりました。')
      return result
    }:null}
}
