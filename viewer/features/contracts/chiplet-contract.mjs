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
  const text=v=>v===undefined||v===null?UNKNOWN:String(v)
  function draw(view){
    clear()
    const tree=view.dies
    const walk=(n,depth)=>{
      const p=document.createElement('p');p.dataset.ccDie=n.id;p.textContent=' '.repeat(depth*2)+n.id
      q('[data-cc-dies]').append(p);n.children.forEach(c=>walk(c,depth+1))
    }
    tree.roots.forEach(n=>walk(n,0))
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
      q('[data-cc-links]').append(b)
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
      const p=document.createElement('p');p.dataset.ccLogRow=r.id;p.dataset.ccLogResult=r.result;p.textContent=`${r.id} ${r.result}`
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

