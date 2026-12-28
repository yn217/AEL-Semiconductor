// Chiplet/Die link view model (docs/53 9.4). Pure functions over a snapshot-pinned payload read through the
// shared read API. Provisional shape: the formal types/API are pending contract review. Missing evidence is
// reported as 'unknown'; it is never filled in from a guess, and 0 is never confused with "not defined".
export const UNKNOWN='unknown'
const isDef=(v)=>v!==undefined&&v!==null
const val=(v)=>isDef(v)?v:UNKNOWN

export function pinCheck(payload,pin){
  const out={snapshot:payload?.snapshot,profile:payload?.profile,stale:false,reasons:[]}
  if(!payload||!isDef(payload.snapshot)||!isDef(payload.profile)){out.stale=true;out.reasons.push('payload without snapshot/profile');return out}
  if(pin&&pin.snapshot!==payload.snapshot){out.stale=true;out.reasons.push('snapshot mismatch')}
  if(pin&&pin.profile!==payload.profile){out.stale=true;out.reasons.push('profile mismatch')}
  return out
}

export function buildDieTree(dies=[]){
  const byId=new Map(),problems=[]
  for(const d of dies){
    if(byId.has(d.id)){problems.push({id:d.id,problem:'duplicate id'});continue}
    byId.set(d.id,{...d,children:[]})
  }
  const roots=[]
  for(const n of byId.values()){
    if(!isDef(n.parentId)){roots.push(n);continue}
    const p=byId.get(n.parentId)
    if(p)p.children.push(n)
    else{problems.push({id:n.id,problem:'unknown parent '+n.parentId});roots.push(n)}
  }
  for(const n of byId.values()){
    const seen=new Set([n.id]);let p=byId.get(n.parentId)
    while(p){if(seen.has(p.id)){problems.push({id:n.id,problem:'parent cycle'});break}seen.add(p.id);p=byId.get(p.parentId)}
  }
  return {roots,problems}
}

export function dieDepths(roots=[]){
  const out=[]
  const walk=(n,depth)=>{out.push({id:n.id,depth});n.children.forEach(c=>walk(c,depth+1))}
  roots.forEach(n=>walk(n,0))
  return out
}

// Evidence recorded against another snapshot/profile is shown but is not a current pass.
export function currentEvidence(logs=[],pin){
  return logs.map(l=>({...l,current:l.snapshot===pin?.snapshot&&l.profile===pin?.profile}))
}

// Core (chiplet_view.py) judges endpoints, accept permission, lanes and logs; this only reshapes them for drawing.
export function buildChipletView(payload,pin){
  const anchors=(v)=>Array.isArray(v)&&v.length?[...v]:UNKNOWN
  const links=(payload?.links||[]).map(l=>({id:l.id,contract:l.contract,state:l.state,lanes:l.lanes,judgement:l.judgement,
    sourceAnchorRefs:anchors(l.sourceAnchorRefs),rtlAnchorRefs:anchors(l.rtlAnchorRefs)}))
  return {pin:pinCheck(payload,pin),dies:buildDieTree(payload?.dies),links,logs:payload?.logs||[],exploration:payload?.exploration}
}

export function shownValue(v){return v===undefined||v===null?UNKNOWN:typeof v==='object'?JSON.stringify(v):String(v)}

export function logPair(row){return {left:shownValue(row.left?.value),right:shownValue(row.right?.value)}}

function table(head,rows){
  const t=document.createElement('table'),thead=document.createElement('tr'),body=document.createElement('tbody')
  for(const h of head){const th=document.createElement('th');th.textContent=h;thead.append(th)}
  t.append(thead,body)
  for(const {attrs,cells} of rows){
    const tr=document.createElement('tr');Object.assign(tr.dataset,attrs)
    for(const c of cells){const td=document.createElement('td');td.textContent=shownValue(c);tr.append(td)}
    body.append(tr)
  }
  return t
}

function drawContractTable(link){
  const t=table(['項目','a','b','結果'],link.contract.rows.map(r=>({attrs:{ccContractField:r.field,ccContractResult:shownValue(r.result)},
    cells:[r.field,r.a,r.b,r.result]})))
  t.dataset.ccContract=link.id
  return t
}

function drawLaneTable(link){
  const t=table(['lane','width','status','repairMapping'],link.lanes.rows.map(r=>({attrs:{ccLane:shownValue(r.id),ccLaneStatus:shownValue(r.status)},
    cells:[r.id,r.width,r.status,r.repairMapping]})))
  t.dataset.ccLanes=link.id
  return t
}

function drawStateTable(link){
  const s=link.state
  const t=table(['link','active','trainingState','acceptAllowed','recovery'],[{attrs:{ccLinkState:shownValue(link.id)},
    cells:[link.id,s.active,s.trainingState,s.acceptAllowed,s.recovery]}])
  t.dataset.ccLinkStateTable=link.id
  return t
}

function drawFindings(link){
  const findings=link.judgement?.findings||[]
  const t=table(['finding','severity','state','values'],findings.map(f=>({attrs:{ccFinding:shownValue(f.code)},
    cells:[f.code,f.severity,f.state,f.values]})))
  t.dataset.ccFindingsTable=link.id
  return t
}

export function setupChipletContract(button,{request,snapshot,profileId,jump}){
  const dialog=document.createElement('dialog')
  dialog.id='chiplet-contract-view';dialog.className='decision-preview';dialog.setAttribute('aria-label','Chiplet契約')
  dialog.innerHTML='<header><strong>Chiplet契約 (候補)</strong><button data-close>閉じる</button></header>'+
    '<label>対象profile <input data-cc-target-profile></label> <label>対象版 <input data-cc-target-snapshot></label> <button data-cc-load>読込</button>'+
    '<p role="status" data-cc-status></p><div data-cc-dies></div><div data-cc-links></div><div data-cc-logs></div><div data-cc-exploration></div><p data-cc-selected></p><div data-cc-anchors></div>'
  document.body.append(dialog)
  const q=s=>dialog.querySelector(s)
  const status=q('[data-cc-status]')
  const log=[];dialog.dataset.ccLog='[]'
  const record=e=>{log.push(e);dialog.dataset.ccLog=JSON.stringify(log)}
  const clear=()=>{for(const s of ['[data-cc-dies]','[data-cc-links]','[data-cc-logs]','[data-cc-exploration]'])q(s).replaceChildren()}
  const text=shownValue
  function draw(view){
    clear()
    const tree=view.dies
    for(const {id,depth} of dieDepths(tree.roots)){
      const p=document.createElement('p');p.dataset.ccDie=id;p.dataset.ccDieDepth=depth;p.textContent=id
      p.style.paddingLeft=`${depth*1.5}em`;q('[data-cc-dies]').append(p)
    }
    for(const pr of tree.problems){const p=document.createElement('p');p.dataset.ccDieProblem=pr.id;p.textContent=pr.id+': '+pr.problem;q('[data-cc-dies]').append(p)}
    for(const l of view.links){
      const b=document.createElement('button')
      b.dataset.ccLink=l.id;b.dataset.ccAccept=text(l.state.acceptAllowed);b.dataset.ccActive=text(l.state.active)
      b.dataset.ccDegraded=text(l.lanes.degraded);b.dataset.ccLaneTotal=text(l.lanes.totalWidth)
      b.dataset.ccMismatch=l.contract.rows.filter(r=>r.result==='mismatch').map(r=>r.field).join(',')
      const findings=(l.judgement?.findings||[]).map(f=>f.code)
      b.dataset.ccJudgement=text(l.judgement?.status);b.dataset.ccFindings=findings.join(',')
      b.textContent=`${l.id} active ${text(l.state.active)} / accept ${text(l.state.acceptAllowed)} / lanes ${text(l.lanes.totalWidth)} degraded ${text(l.lanes.degraded)} / `+
        l.contract.rows.map(r=>`${r.field}:${r.result}`).join(' ')+` / judgement ${text(l.judgement?.status)}`+(findings.length?` [${findings.join(', ')}]`:'')
      b.addEventListener('click',()=>{
        const id='link:'+l.id;dialog.dataset.ccSelected=id;q('[data-cc-selected]').textContent=id+' source '+[].concat(l.sourceAnchorRefs).join(',')+' rtl '+[].concat(l.rtlAnchorRefs).join(',')
        const box=q('[data-cc-anchors]');box.replaceChildren()
        for(const [side,refs] of [['原文',l.sourceAnchorRefs],['RTL/検証',l.rtlAnchorRefs]])for(const ref of [].concat(refs||[])){
          const a=document.createElement('button');a.dataset.ccAnchor=ref;a.textContent=side+' '+ref
          a.addEventListener('click',()=>{dialog.dataset.ccJump=ref;record({jump:ref});jump?.(ref)})
          box.append(a)
        }
        record({select:'link',id:l.id,sourceAnchorRefs:l.sourceAnchorRefs,rtlAnchorRefs:l.rtlAnchorRefs})
      })
      const box=document.createElement('section');box.dataset.ccLinkBox=l.id
      box.append(b,drawStateTable(l),drawContractTable(l),drawLaneTable(l),drawFindings(l))
      q('[data-cc-links]').append(box)
    }
    const plan=view.exploration
    if(plan){
      const heading=document.createElement('strong');heading.textContent='組合せ探索（候補・未承認）';q('[data-cc-exploration]').append(heading)
      for(const row of plan.rows){
        const p=document.createElement('p');p.dataset.ccAxis=row.key;p.dataset.ccAxisState=row.state
        p.textContent=row.key+' / '+row.state+' / '+(row.obligationMapping||'未対応')+' '+row.caseRefs.join(', ')
        q('[data-cc-exploration]').append(p)
      }
    }
    for(const r of view.logs){
      const {left,right}=logPair(r),p=document.createElement('p')
      p.dataset.ccLogRow=text(r.id);p.dataset.ccLogResult=text(r.result);p.dataset.ccLogLeft=left;p.dataset.ccLogRight=right
      p.textContent=`${text(r.id)} 左: ${left} / 右: ${right} → ${text(r.result)}`
      q('[data-cc-logs]').append(p)
    }
  }
  async function load(){
    clear()
    const query=new URLSearchParams({snapshot:snapshot.snapshotId,profile:profileId})
    const tp=q('[data-cc-target-profile]').value.trim(),ts=q('[data-cc-target-snapshot]').value.trim()
    if(tp)query.set('targetProfile',tp)
    if(ts)query.set('targetSnapshot',ts)
    status.textContent='取得中…'
    try{
      const response=await request('/api/v1/chiplet-contract?'+query)
      if(!response.ok)throw new Error(response.status===409?'スナップショットを再読込してください':'取得できません')
      const payload=await response.json()
      if(payload.snapshotId!==snapshot.snapshotId||payload.profileId!==profileId)throw new Error('版またはprofileが一致しません')
      const data=payload.data
      status.dataset.ccStatus=data.status
      if(data.status!=='ok'){status.textContent=`${data.status}: ${data.reason||''}`;record({load:data.status});return}
      status.textContent=`完了 (${data.provenance||'unspecified'})`
      draw(buildChipletView(data,{snapshot:data.snapshot,profile:data.profile}))
      record({load:'ok',links:data.links.length})
    }catch(error){
      status.textContent=error.message;record({error:error.message})
    }
  }
  q('[data-cc-load]').addEventListener('click',load)
  q('[data-close]').addEventListener('click',()=>dialog.close())
  button.addEventListener('click',()=>dialog.showModal?.())
  return {load}
}

