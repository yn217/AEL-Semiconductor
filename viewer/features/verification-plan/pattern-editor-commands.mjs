// 68章 6.3 row commands, obligation display and review model. Mirrors pattern_drafts.py rules; no new rules.
const UNKNOWN='未判定'
const LIST={step:'stimulus',checkpoint:'expected'}
const PREFIX={stimulus:'ST',expected:'CP'}

const clone=v=>structuredClone(v)

function issueId(session,list){
  const used=new Set(session.issued)
  const re=new RegExp('^'+PREFIX[list]+'-(\\d+)$')
  let n=Math.max(0,...[...used].map(i=>re.exec(i)).filter(Boolean).map(m=>Number(m[1])))+1
  while(used.has(`${PREFIX[list]}-${String(n).padStart(2,'0')}`))n++
  const id=`${PREFIX[list]}-${String(n).padStart(2,'0')}`
  session.issued.push(id)
  return id
}

export function createEditorSession(pattern,{revision=null,origin=null}={}){
  if(!pattern||pattern.kind!=='VerificationPattern')throw Error('検証パタンではありません。')
  return {base:clone(pattern),draft:clone(pattern),revision,origin,selected:null,log:[],
    issued:[...pattern.stimulus,...pattern.expected].map(r=>r.id)}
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
    if(list==='stimulus')row={event:'',action:''}
    else{
      const ref=sel?.kind==='checkpoint'?session.draft.expected.find(c=>c.id===sel.id)?.stimulusRef
        :sel?.kind==='step'?sel.id:null
      if(!session.draft.stimulus.some(s=>s.id===ref))return fail('stimulus-required')
      row={stimulusRef:ref,expected:'TBD',observables:[],obligationRefs:[]}
    }
    row.id=issueId(session,list)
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
    session.selected=null
    return {ok:true,id}
  },
}

// Registers commands that share availability between toolbar, menu and keyboard.
export function registerPatternEditorCommands(registry,session,{obligations={},external=[],onChange=()=>{}}={}){
  const has=()=>locate(session)!==null
  const defs=[
    ['pattern.row.add','行を追加',()=>true,()=>ROW_OPERATIONS.add(session)],
    ['pattern.row.duplicate','行を複製',has,()=>ROW_OPERATIONS.duplicate(session)],
    ['pattern.row.move-up','上へ移動',()=>has()&&locate(session).i>0,()=>ROW_OPERATIONS.move(session,{offset:-1})],
    ['pattern.row.move-down','下へ移動',()=>{const a=locate(session);return a!==null&&a.i<a.rows.length-1},()=>ROW_OPERATIONS.move(session,{offset:1})],
    ['pattern.row.delete','行を削除',has,()=>ROW_OPERATIONS.delete(session,{external})],
    ['pattern.row.obligations','関連義務を表示',has,()=>({ok:true,obligations:relatedObligations(session,session.selected,obligations)})],
  ]
  for(const [id,label,enabledPredicate,op] of defs)
    registry.register({id,label,scope:'pattern-editor',ariaLabel:label,enabledPredicate,
      execute:()=>{
        const r=op()
        session.log.push({command:id,selected:session.selected?.id??null,ok:r.ok,reason:r.reason??null})
        if(r.ok)onChange(id,r)
        return r
      }})
  return defs.map(d=>d[0])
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
