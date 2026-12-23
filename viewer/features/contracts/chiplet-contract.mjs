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

const CONTRACT_FIELDS=['width','payloadFormat','creditUnit','clockRelation']

// A field missing on either end is 'unknown', not a match or a mismatch.
export function compareEndpoints(link){
  const [a,b]=link.endpoints||[]
  if(!a||!b)return {linkId:link.id,complete:false,rows:CONTRACT_FIELDS.map(f=>({field:f,a:UNKNOWN,b:UNKNOWN,result:UNKNOWN}))}
  const rows=CONTRACT_FIELDS.map(field=>{
    const av=a[field],bv=b[field]
    const result=!isDef(av)||!isDef(bv)?UNKNOWN:(av===bv?'match':'mismatch')
    return {field,a:val(av),b:val(bv),result}
  })
  return {linkId:link.id,complete:true,rows}
}

// Link active and acceptance permission are separate facts; acceptance comes only from the TrainingRule.
export function linkState(link,rules=[]){
  const rule=rules.find(r=>r.state===link.trainingState)
  const accept=!rule||!isDef(rule.acceptAllowed)?UNKNOWN:rule.acceptAllowed
  return {linkId:link.id,active:val(link.active),trainingState:val(link.trainingState),acceptAllowed:accept,
    recovery:rule&&isDef(rule.recovery)?rule.recovery:UNKNOWN}
}

export function laneTable(link){
  const rows=(link.lanes||[]).map(l=>({id:l.id,width:val(l.width),status:val(l.status),repairMapping:val(l.repairMapping)}))
  const total=rows.some(r=>r.width===UNKNOWN)?UNKNOWN:rows.reduce((s,r)=>s+r.width,0)
  const declared=link.endpoints?.[0]?.width
  const statusKnown=rows.every(r=>r.status!==UNKNOWN)
  const degraded=!isDef(declared)||total===UNKNOWN||!statusKnown?UNKNOWN
    :total<declared||rows.some(r=>r.status!=='ok')
  return {linkId:link.id,rows,totalWidth:total,degraded}
}

// Unpaired entries are missing evidence, not a pass.
export function compareLogs(left=[],right=[]){
  const r=new Map(right.map(e=>[e.id,e]))
  const seen=new Set(),rows=[]
  for(const e of left){
    const o=r.get(e.id);seen.add(e.id)
    rows.push({id:e.id,left:e,right:o||null,result:!o?'missing-right':(e.value===o.value?'match':'mismatch')})
  }
  for(const e of right)if(!seen.has(e.id))rows.push({id:e.id,left:null,right:e,result:'missing-left'})
  return rows
}

// Evidence recorded against another snapshot/profile is shown but is not a current pass.
export function currentEvidence(logs=[],pin){
  return logs.map(l=>({...l,current:l.snapshot===pin?.snapshot&&l.profile===pin?.profile}))
}

export function buildChipletView(payload,pin){
  const anchors=(v)=>Array.isArray(v)&&v.length?[...v]:UNKNOWN
  const links=(payload?.links||[]).map(l=>({id:l.id,sourceAnchorRefs:anchors(l.sourceAnchorRefs),rtlAnchorRefs:anchors(l.rtlAnchorRefs),contract:compareEndpoints(l),state:linkState(l,payload.trainingRules),lanes:laneTable(l)}))
  return {pin:pinCheck(payload,pin),dies:buildDieTree(payload?.dies),links,
    logs:compareLogs(payload?.logs?.left,payload?.logs?.right)}
}
