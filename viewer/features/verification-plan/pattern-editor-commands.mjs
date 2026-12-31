// 68章 6.3 row commands, obligation display and review model. Mirrors pattern_drafts.py rules; no new rules.
const UNKNOWN='未判定'
const LIST={step:'stimulus',checkpoint:'expected'}
const PREFIX={stimulus:'ST',expected:'CP'}

const clone=v=>structuredClone(v)

function issueId(session,list){
  const used=new Set(session.issued)
  if(session.nextId){
    const id=session.nextId;session.nextId=null
    if(used.has(id)||!id.startsWith(PREFIX[list]+'-'))throw Error('発行された ID が無効です。')
    session.issued.push(id);return id
  }
  const re=new RegExp('^'+PREFIX[list]+'-(\\d+)$')
  let n=Math.max(0,...[...used].map(i=>re.exec(i)).filter(Boolean).map(m=>Number(m[1])))+1
  while(used.has(`${PREFIX[list]}-${String(n).padStart(2,'0')}`))n++
  const id=`${PREFIX[list]}-${String(n).padStart(2,'0')}`
  session.issued.push(id)
  return id
}

export function createEditorSession(pattern,{revision=null,origin=null,context=null}={}){
  if(!pattern||pattern.kind!=='VerificationPattern')throw Error('検証パタンではありません。')
  const canonical=clone(pattern)
  for(const key of ['reviewState','canApprove','previousReviewId','reviewReason','reviewDecision','reviewChanges',
    'reproposalOf','reproposalOrigin','reproposalBasis','targetDigest'])delete canonical[key]
  return {base:canonical,draft:clone(canonical),reviewState:pattern.reviewState??null,revision,origin,
    context:context?clone(context):null,selected:null,log:[],typedFields:{},tbd:{},
    issued:[...pattern.stimulus,...pattern.expected].map(r=>r.id)}
}

export function setEditorTypedField(session,name,{freeText=null,typed=null}={}){
  if(!['reset','domain','sample','post'].includes(name)||freeText!==null&&typed!==null||
    freeText!==null&&typeof freeText!=='string'||typed!==null&&(typeof typed!=='object'||Array.isArray(typed)))
    throw Error('自由記述と型付き値を混在できません。')
  if(freeText===null&&typed===null)delete session.typedFields[name]
  else session.typedFields[name]=freeText!==null?{mode:'free',value:freeText}:{mode:'typed',value:clone(typed)}
}

// Create from an explicitly selected combination expectation. The origin is kept
// outside the canonical pattern so it cannot silently become a specification fact.
export function createEditorFromCase(pattern,{revision=pattern?.revision,caseId,expectationId,sourceRefs,context=null}={}){
  if(![caseId,expectationId].every(v=>typeof v==='string'&&v.trim())||
    !Array.isArray(sourceRefs)||!sourceRefs.length||sourceRefs.some(v=>typeof v!=='string'||!v.trim()))
    throw Error('組合せ、期待、原文参照が必要です。')
  return createEditorSession(pattern,{revision,context,origin:{caseId,expectationId,sourceRefs:[...sourceRefs]}})
}

function locate(session,sel=session.selected){
  const list=sel&&LIST[sel.kind]
  const i=list?session.draft[list].findIndex(r=>r.id===sel.id):-1
  return i<0?null:{list,i,rows:session.draft[list]}
}

export function referencesOf(session,sel,external=[]){
  const at=locate(session,sel)
  if(!at)return []
  const refs=at.list==='stimulus'?session.draft.expected.filter(c=>c.stimulusRef===sel.id).map(c=>['checkpoint',c.id]):[]
  return [...refs,...external.filter(([,,target])=>target===sel.id).map(([k,i])=>[k,i])]
}

// Deletion never cascades into checkpoints, traces or obligations.
export function deletionImpact(session,selection=session.selected,external=[]){
  const at=locate(session,selection)
  if(!at)return null
  const row=at.rows[at.i]
  const refs=referencesOf(session,selection,external)
  return {selection:{...selection},references:refs,
    obligations:[...(row.obligationRefs||[])],removable:refs.length===0}
}

// Unknown obligations stay unknown; nothing is inferred.
export function relatedObligations(session,sel,obligations={}){
  const {draft}=session
  const cps=draft.expected.filter(c=>sel.kind==='checkpoint'?c.id===sel.id:c.stimulusRef===sel.id)
  return cps.flatMap(c=>(c.obligationRefs||[]).map(o=>({checkpoint:c.id,obligation:o,
    requirementId:obligations[o]?.requirementId??null,status:obligations[o]?'known':'unknown'})))
}

const fail=reason=>({ok:false,reason})

export const ROW_OPERATIONS={
  add(session,{external}={}){
    const sel=session.selected
    const kind=sel?.kind??'step', list=LIST[kind], rows=session.draft[list]
    let row
    if(list==='stimulus')row={event:'',action:'',repeat:1}
    else{
      const ref=sel?.kind==='checkpoint'?session.draft.expected.find(c=>c.id===sel.id)?.stimulusRef
        :sel?.kind==='step'?sel.id:null
      if(!session.draft.stimulus.some(s=>s.id===ref))return fail('stimulus-required')
      row={stimulusRef:ref,timing:'',observables:[],obligationRefs:[]}
    }
    row.id=issueId(session,list)
    if(list==='expected')session.tbd[row.id]=['expected']
    const at=locate(session)
    rows.splice(at?at.i+1:rows.length,0,row)
    session.selected={kind,id:row.id}
    return {ok:true,id:row.id}
  },
  duplicate(session){
    const at=locate(session)
    if(!at)return fail('no-selection')
    const copy=clone(at.rows[at.i])
    copy.id=issueId(session,at.list)
    if(session.tbd[session.selected.id])session.tbd[copy.id]=[...session.tbd[session.selected.id]]
    at.rows.splice(at.i+1,0,copy)
    session.selected={kind:session.selected.kind,id:copy.id}
    return {ok:true,id:copy.id}
  },
  move(session,{offset}){
    const at=locate(session)
    if(!at)return fail('no-selection')
    if(offset!==-1&&offset!==1)return fail('invalid-offset')
    const t=at.i+offset
    if(t<0||t>=at.rows.length)return fail('boundary')
    ;[at.rows[at.i],at.rows[t]]=[at.rows[t],at.rows[at.i]]
    return {ok:true,id:session.selected.id}
  },
  delete(session,{external=[]}={}){
    const at=locate(session)
    if(!at)return fail('no-selection')
    const refs=referencesOf(session,session.selected,external)
    if(refs.length)return {ok:false,reason:'referenced',refs}
    at.rows.splice(at.i,1)
    const id=session.selected.id
    delete session.tbd[id]
    session.selected=null
    return {ok:true,id}
  },
}

// Registers commands that share availability between toolbar, menu and keyboard.
export function registerPatternEditorCommands(registry,session,{obligations={},external=[],issueCoreId=null,onChange=()=>{}}={}){
  const has=()=>locate(session)!==null
  const defs=[
    ['pattern.row.add','行を追加',()=>true,()=>ROW_OPERATIONS.add(session)],
    ['pattern.checkpoint.add','期待行を追加',()=>session.draft.stimulus.length>0&&has(),()=>{
      const at=locate(session)
      const ref=session.selected.kind==='step'?session.selected.id:at.rows[at.i].stimulusRef
      if(!session.draft.stimulus.some(s=>s.id===ref))return fail('stimulus-required')
      const row={id:issueId(session,'expected'),stimulusRef:ref,timing:'',observables:[],obligationRefs:[]}
      session.tbd[row.id]=['expected']
      session.draft.expected.splice(session.selected.kind==='checkpoint'?at.i+1:session.draft.expected.length,0,row)
      session.selected={kind:'checkpoint',id:row.id}
      return {ok:true,id:row.id}
    }],
    ['pattern.row.duplicate','行を複製',has,()=>ROW_OPERATIONS.duplicate(session)],
    ['pattern.row.move-up','上へ移動',()=>has()&&locate(session).i>0,()=>ROW_OPERATIONS.move(session,{offset:-1})],
    ['pattern.row.move-down','下へ移動',()=>{const a=locate(session);return a!==null&&a.i<a.rows.length-1},()=>ROW_OPERATIONS.move(session,{offset:1})],
    ['pattern.row.delete','行を削除',has,()=>ROW_OPERATIONS.delete(session,{external})],
    ['pattern.row.obligations','関連義務を表示',has,()=>({ok:true,obligations:relatedObligations(session,session.selected,obligations)})],
  ]
  let issuing=false
  for(const [id,label,enabledPredicate,op] of defs)
    registry.register({id,label,scope:'pattern-editor',ariaLabel:label,enabledPredicate,
      execute:async()=>{
        if(issuing)return fail('busy')
        const kind=id==='pattern.checkpoint.add'?'expected':id==='pattern.row.add'?(session.selected?.kind==='checkpoint'?'expected':'stimulus'):
          id==='pattern.row.duplicate'?LIST[session.selected?.kind]:null
        if(issueCoreId&&kind){
          const selected=JSON.stringify(session.selected)
          issuing=true
          try{session.nextId=await issueCoreId(kind,[...session.issued])}
          catch(error){return fail(error.message||'id-issue-failed')}
          finally{issuing=false}
          if(selected!==JSON.stringify(session.selected)){session.nextId=null;return fail('selection-changed')}
        }
        const r=op()
        session.nextId=null
        session.log.push({command:id,selected:session.selected?.id??null,ok:r.ok,reason:r.reason??null})
        if(r.ok&&id!=='pattern.row.obligations')onChange(id,r)
        return r
      }})
  return defs.map(d=>d[0])
}

// Local draft validation follows the canonical VP-001/002 reference rules.
// Missing catalogs remain unknown and cannot establish that a draft is valid.
export function validateEditorSession(session,{revision,obligations=null,requirements=null,context=null}={}){
  const p=session.draft,issues=[],emit=(ruleId,id)=>issues.push({ruleId,id})
  if(context){
    if(!context.snapshotId||!context.profileId||!session.context)emit('CONTEXT-UNKNOWN',p.id)
    else if(context.snapshotId!==session.context.snapshotId||context.profileId!==session.context.profileId)
      emit('CONTEXT-001',p.id)
    if(context.profileId&&!p.profiles?.includes(context.profileId))emit('PROFILE-001',p.id)
  }
  if(revision===undefined||revision===null)emit('REV-UNKNOWN',p.id)
  else if(revision!==session.revision)emit('REV-001',p.id)
  const steps=new Set(p.stimulus.map(s=>s.id)),ids=[...p.stimulus,...p.expected].map(r=>r.id)
  if(new Set(ids).size!==ids.length)emit('ID-001',p.id)
  const covered=new Set()
  for(const cp of p.expected){
    if(!steps.has(cp.stimulusRef)||!cp.obligationRefs?.length||!cp.observables?.length)emit('VP-001',cp.id)
    if(session.tbd[cp.id]||typeof cp.expected!=='string'||!cp.expected.trim()||/^(tbd|tbc|todo|未定|未確定)$/i.test(cp.expected.trim()))emit('EXPECTED-TBD',cp.id)
    for(const id of cp.obligationRefs||[]){
      const ob=obligations?.[id]
      if(!ob){emit(obligations===null?'REF-UNKNOWN':'REF-001',id);continue}
      covered.add(ob.requirementId)
      if(!p.profiles.includes(ob.profileId))emit('VP-001',id)
    }
  }
  if(obligations!==null&&(covered.size!==new Set(p.requirements).size||p.requirements.some(id=>!covered.has(id))))emit('VP-002',p.id)
  for(const id of p.requirements||[])if(requirements===null||!requirements.has(id))emit(requirements===null?'REF-UNKNOWN':'REF-001',id)
  return issues
}

const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b)

// Row-level diff of draft against base: added, removed, moved (order only), changed (with field names).
export function diffPatterns(base,draft){
  const out=[]
  for(const list of ['stimulus','expected']){
    const b=base[list]||[], d=draft[list]||[]
    const bi=new Map(b.map((r,i)=>[r.id,i])), di=new Map(d.map((r,i)=>[r.id,i]))
    for(const r of d)if(!bi.has(r.id))out.push({list,id:r.id,change:'added'})
    for(const r of b)if(!di.has(r.id))out.push({list,id:r.id,change:'removed'})
    const common=d.filter(r=>bi.has(r.id)).map(r=>r.id), baseOrder=b.filter(r=>di.has(r.id)).map(r=>r.id)
    for(const r of d){
      if(!bi.has(r.id))continue
      const o=b[bi.get(r.id)]
      const fields=[...new Set([...Object.keys(o),...Object.keys(r)])].filter(k=>!same(o[k],r[k]))
      if(fields.length)out.push({list,id:r.id,change:'changed',fields})
      if(common.indexOf(r.id)!==baseOrder.indexOf(r.id))out.push({list,id:r.id,change:'moved',from:bi.get(r.id),to:di.get(r.id)})
    }
  }
  return out
}

// Review: source, stimulus, expected, observation, rationale and diff. Missing items are unknown.
export function buildReviewModel(session,{obligations={}}={}){
  const {draft,base,origin}=session
  const sources=origin?.sourceRefs?.length?origin.sourceRefs:null
  return {
    patternId:draft.id,
    baseRevision:session.revision,
    source:{refs:sources??[],state:sources?'known':'unknown'},
    stimulus:draft.stimulus.map(s=>({id:s.id,event:s.event||UNKNOWN,action:s.action||UNKNOWN})),
    checkpoints:draft.expected.map(c=>({
      id:c.id,stimulusRef:c.stimulusRef??null,
      expected:c.expected&&c.expected!=='TBD'?c.expected:'TBD',
      observables:c.observables||[],
      rationale:(c.obligationRefs||[]).map(o=>({obligation:o,requirementId:obligations[o]?.requirementId??null,
        status:obligations[o]?'known':'unknown'})),
    })),
    diff:diffPatterns(base,draft),
  }
}

const el=(tag,t)=>{const n=document.createElement(tag);if(t!==undefined)n.textContent=t;return n}

export function renderEditorToolbar(root,registry,commandIds,context={}){
  const bar=el('div');bar.dataset.part='row-commands';bar.setAttribute('role','toolbar')
  for(const id of commandIds){
    const c=registry.get(id)
    const b=el('button',c.label);b.type='button';b.dataset.command=id;b.setAttribute('aria-label',c.ariaLabel)
    b.disabled=!c.enabledPredicate(context)
    b.onclick=()=>registry.run(id,context)
    bar.append(b)
  }
  root.replaceChildren(bar)
  return bar
}

export function renderReview(root,review){
  const sec=el('section');sec.dataset.part='review'
  sec.append(el('strong','レビュー '+review.patternId))
  const add=(part,title,lines)=>{
    const d=el('div');d.dataset.part=part;d.append(el('b',title))
    for(const l of lines)d.append(el('div',l))
    sec.append(d)
  }
  add('review-source','原文',review.source.state==='known'?review.source.refs:[UNKNOWN])
  add('review-stimulus','刺激',review.stimulus.map(s=>`${s.id}: ${s.event} / ${s.action}`))
  add('review-expected','期待',review.checkpoints.map(c=>`${c.id}: ${c.expected}`))
  add('review-observation','観測',review.checkpoints.map(c=>`${c.id}: ${c.observables.join(', ')||UNKNOWN}`))
  add('review-rationale','根拠',review.checkpoints.flatMap(c=>c.rationale.length
    ?c.rationale.map(r=>`${c.id}: ${r.obligation} (${r.requirementId??UNKNOWN})`):[`${c.id}: ${UNKNOWN}`]))
  add('review-diff','変更差分',review.diff.length
    ?review.diff.map(d=>`${d.change} ${d.id}`+(d.fields?' ['+d.fields.join(', ')+']':'')):['変更なし'])
  root.replaceChildren(sec)
  return sec
}
