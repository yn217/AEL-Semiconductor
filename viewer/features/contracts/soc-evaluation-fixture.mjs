// docs/99 8.4 operation scenarios. Pure evaluation of caller-supplied records:
// anything not backed by recorded evidence is returned as unknown, never as a pass.
export const chainStages = Object.freeze(['requirement','rtl','pattern','checker','waveform'])
export const scenarioKinds = Object.freeze([
  'requirement-chain','combination-gap','same-name-instance','profile-change',
  'stale-evidence','diagram-overlay','multi-ip-impact','scale-measurement'
])
const fixedPerformanceFixtures = new Set(['96-fixed'])
const nonEvidence = new Set(['demo','not_run','not_implemented'])

const unspecified='unspecified'
const isNonEvidence=r=>nonEvidence.has(String(r.executionStatus||'').toLowerCase())
const result=(status,diagnostics=[],extra={})=>({status,diagnostics,...extra})

function mixedContext(records){
  const snapshots=new Set(records.map(r=>r.snapshot).filter(Boolean))
  const profiles=new Set(records.map(r=>r.profile).filter(Boolean))
  if(snapshots.size>1)return 'mixed_snapshot'
  if(profiles.size>1)return 'mixed_profile'
  return ''
}

function clockMix(records){
  const domains=new Set(records.map(r=>r.clockDomain).filter(Boolean))
  if(domains.size<2)return false
  const bridges=new Map(records.filter(r=>r.stage==='bridge'&&Array.isArray(r.domainRefs)&&r.sourceAnchor)
    .map(r=>[r.id,new Set(r.domainRefs)]))
  return records.some(r=>r.clockDomain&&[...domains].some(d=>d!==r.clockDomain&&
    !(bridges.get(r.bridgeRef)?.has(r.clockDomain)&&bridges.get(r.bridgeRef)?.has(d))))
}

function linkedChain(records){
  const byId=new Map(records.map(r=>[r.id,r]))
  if(byId.size!==records.length||records.some(r=>!r.id))return false
  function linked(record,index){
    if(record.stage!==chainStages[index])return false
    if(index===0)return true
    return Array.isArray(record.upstreamRefs)&&record.upstreamRefs.some(id=>{
      const previous=byId.get(id)
      return previous&&linked(previous,index-1)
    })
  }
  return records.some(r=>r.stage==='waveform'&&linked(r,chainStages.length-1))
}

// Traverse only recorded directed connections. This is a structural impact
// candidate, not a claim that a requirement or verification result changed.
export function impactFrom(scenario,instancePath){
  const assessment=evaluateScenario(scenario)
  if(scenario?.kind!=='multi-ip-impact'||assessment.status!=='ok')
    return result('unknown',['impact_context_unavailable'])
  const records=scenario.records.filter(r=>!isNonEvidence(r))
  const instances=new Map(records.filter(r=>r.stage==='rtl'&&r.instancePath&&r.ip)
    .map(r=>[r.instancePath,r]))
  if(!instances.has(instancePath))return result('unknown',['unknown_instance'])
  const outgoing=new Map()
  for(const edge of records.filter(r=>r.stage==='connection')){
    if(!instances.has(edge.from)||!instances.has(edge.to))continue
    if(!outgoing.has(edge.from))outgoing.set(edge.from,[])
    outgoing.get(edge.from).push(edge)
  }
  const visited=new Set([instancePath]), queue=[instancePath], affected=[]
  for(let i=0;i<queue.length;i++){
    for(const edge of outgoing.get(queue[i])||[]){
      if(visited.has(edge.to))continue
      visited.add(edge.to);queue.push(edge.to)
      affected.push({instancePath:edge.to,ip:instances.get(edge.to).ip,connectionRef:edge.id,from:edge.from})
    }
  }
  return result('ok',[],{source:instancePath,affected})
}

export function evaluateScenario(scenario){
  if(!scenario||!scenarioKinds.includes(scenario.kind))return result('unsupported',['unknown_scenario_kind'])
  const records=Array.isArray(scenario.records)?scenario.records:[]
  if(!records.length)return result('unknown',['no_records'])
  const mixed=mixedContext(records)
  if(mixed)return result('rejected',[mixed])
  const excluded=records.filter(isNonEvidence)
  const base={excluded:excluded.map(r=>r.id)}
  const usable=records.filter(r=>!isNonEvidence(r))
  switch(scenario.kind){
  case 'requirement-chain':{
    const present=new Set(usable.map(r=>r.stage))
    const missing=chainStages.filter(s=>!present.has(s))
    if(clockMix(usable))return result('rejected',['clock_domain_mixed'],base)
    if(missing.length)return result('unknown',missing.map(s=>`missing_${s}`),base)
    if(usable.some(r=>!r.snapshot||!r.profile||r.snapshot==='unspecified'||r.profile==='unspecified'))
      return result('unknown',['missing_context'],base)
    return linkedChain(usable)?result('ok',[],base):result('unknown',['unlinked_chain'],base)
  }
  case 'combination-gap':{
    const cells=usable.filter(r=>r.stage==='cell')
    if(!cells.length)return result('unknown',['no_cell'],base)
    const gaps=cells.filter(r=>!(r.patternRef&&usable.some(x=>x.id===r.patternRef&&x.stage==='pattern'))&&
      !(r.gapRef&&usable.some(x=>x.id===r.gapRef&&x.stage==='gap')))
    return gaps.length?result('unknown',['cell_without_pattern_or_gap'],{...base,cells:gaps.map(r=>r.id)}):result('ok',[],base)
  }
  case 'same-name-instance':{
    const paths=new Set(usable.map(r=>r.instancePath))
    if(paths.has(undefined)||paths.has(''))return result('unknown',['missing_instance_path'],base)
    const definitions=new Set(usable.map(r=>r.ip))
    if(definitions.has(undefined)||definitions.has('')||definitions.size!==1)return result('unknown',['different_or_unknown_definition'],base)
    return paths.size<2?result('unknown',['single_instance'],base):result('ok',[],{...base,instances:[...paths]})
  }
  case 'profile-change':
    if(!scenario.profile||scenario.profile===unspecified)return result('unknown',['no_target_profile'],base)
    if(!usable.length||usable.some(r=>!r.profile||r.profile===unspecified))return result('unknown',['missing_record_profile'],base)
    return usable.some(r=>r.profile!==scenario.profile)
      ?result('rejected',['profile_differs_from_target'],base):result('ok',[],base)
  case 'stale-evidence':{
    const current=scenario.currentVersion
    if(!current)return result('unknown',['no_current_version'],base)
    const known=usable.filter(r=>r.version&&r.version!==unspecified&&r.executionRef&&
      ['pass','fail','passed','failed','completed'].includes(String(r.executionStatus||'').toLowerCase()))
    if(!known.length||known.length!==usable.length)return result('unknown',['no_evidence_version'],base)
    const stale=known.filter(r=>r.version!==current)
    return stale.length?result('stale',['evidence_version_old'],{...base,stale:stale.map(r=>r.id)}):result('ok',[],base)
  }
  case 'diagram-overlay':{
    const bad=usable.filter(r=>!r.sourceAnchor||!r.baseDigest||!r.currentBaseDigest||r.baseDigest!==r.currentBaseDigest)
    if(!usable.length)return result('unknown',['no_diagram'],base)
    return bad.length?result('unknown',['overlay_without_anchor'],{...base,missing:bad.map(r=>r.id)}):result('ok',[],base)
  }
  case 'multi-ip-impact':{
    const instances=new Map(usable.filter(r=>r.stage==='rtl'&&r.instancePath&&r.ip).map(r=>[r.instancePath,r.ip]))
    const edges=usable.filter(r=>r.stage==='connection'&&instances.has(r.from)&&instances.has(r.to))
    const ips=new Set(edges.flatMap(r=>[instances.get(r.from),instances.get(r.to)]))
    return ips.size<2?result('unknown',['no_cross_ip_connection'],base):result('ok',[],{...base,ips:[...ips],connections:edges.map(r=>r.id)})
  }
  case 'scale-measurement':{
    if(fixedPerformanceFixtures.has(scenario.fixtureId))return result('rejected',['mixed_with_fixed_96_data'],base)
    const m=scenario.measurement
    if(!scenario.fixtureId||!m||!Number.isSafeInteger(m.records)||m.records<=0)return result('unknown',['no_measurement'],base)
    return result('ok',[],{...base,scale:m.records,measurementKind:m.kind||'unspecified'})
  }
  }
}

export function renderScenarioResult(host,scenario,outcome,onSelect=()=>{}){
  host.replaceChildren()
  const box=document.createElement('section')
  box.dataset.socScenario=scenario?.kind||''
  box.dataset.socStatus=outcome.status
  box.dataset.socDiagnostics=outcome.diagnostics.join(',')
  box.dataset.socRecords=String((scenario?.records||[]).length)
  box.textContent=`${scenario?.kind||'-'}: ${outcome.status}${outcome.diagnostics.length?' ('+outcome.diagnostics.join(', ')+')':''}`
  if(outcome.scale!=null) {
    const scale=document.createElement('p')
    scale.textContent=`SoC 規模 ${outcome.scale} · ${outcome.measurementKind} · 性能実測は別途必要です。`
    box.append(scale)
  }
  if(outcome.connections?.length){
    const connections=document.createElement('p')
    connections.textContent='接続候補 · '+outcome.connections.join(', ')
    box.append(connections)
  }
  const impact=document.createElement('section')
  if(scenario?.kind==='multi-ip-impact'){
    impact.setAttribute('aria-live','polite')
    impact.textContent='RTL instance を選択すると記録済み接続の下流候補を表示します。'
    box.append(impact)
  }
  const list=document.createElement('ul')
  for(const record of scenario?.records||[]){
    const item=document.createElement('li')
    item.dataset.socRecord=record.id||''
    const select=document.createElement('button'),detail=document.createElement('pre')
    select.type='button';select.textContent=[record.id,record.stage,record.instancePath,record.ip,record.clockDomain,
      record.executionStatus].filter(Boolean).join(' · ')
    detail.hidden=true;detail.textContent=JSON.stringify(record,null,2)
    select.setAttribute('aria-expanded','false')
    select.onclick=()=>{
      detail.hidden=!detail.hidden;select.setAttribute('aria-expanded',String(!detail.hidden))
      if(!detail.hidden){
        box.dataset.socSelected=record.id||'';onSelect(record)
        if(scenario?.kind==='multi-ip-impact'&&record.stage==='rtl'){
          const projection=impactFrom(scenario,record.instancePath)
          impact.textContent=projection.status==='ok'
            ?'下流候補 · '+(projection.affected.map(a=>`${a.instancePath} (${a.connectionRef})`).join(' · ')||'記録済み接続なし')
            :'影響範囲は未判定です。'
        }
      }
    }
    item.append(select,detail)
    list.append(item)
  }
  box.append(list)
  host.append(box)
}

export function setupSocEvaluation(button,{request,snapshot,profileId}){
  const dialog=document.createElement('dialog')
  dialog.id='soc-evaluation-view';dialog.className='decision-preview';dialog.setAttribute('aria-label','SoC評価シナリオ')
  dialog.innerHTML='<header><strong>SoC評価シナリオ (候補)</strong><button data-close>閉じる</button></header>'+
    '<label>シナリオ <select data-soc-kind></select></label> <label>対象profile <input data-soc-target></label> '+
    '<label>現行版 <input data-soc-version></label> <button data-soc-run>評価</button>'+
    '<p role="status" data-soc-status></p><div data-soc-body></div>'
  document.body.append(dialog)
  const kind=dialog.querySelector('[data-soc-kind]'),status=dialog.querySelector('[data-soc-status]'),body=dialog.querySelector('[data-soc-body]')
  for(const k of scenarioKinds)kind.append(new Option(k,k))
  const log=[]
  let sequence=0
  dialog.dataset.socLog='[]'
  const run=async()=>{
    const requestSequence=++sequence
    const selectedKind=kind.value
    const query=new URLSearchParams({snapshot:snapshot.snapshotId,profile:profileId,kind:kind.value})
    const target=dialog.querySelector('[data-soc-target]').value.trim(),version=dialog.querySelector('[data-soc-version]').value.trim()
    if(target)query.set('targetProfile',target)
    if(version)query.set('version',version)
    status.textContent='取得中…'
    try{
      const response=await request('/api/v1/soc-evaluation?'+query)
      if(!response.ok)throw new Error(response.status===409?'スナップショットを再読込してください':'取得できません')
      const payload=await response.json()
      if(requestSequence!==sequence)return
      if(payload.snapshotId!==snapshot.snapshotId||payload.profileId!==profileId)throw new Error('版またはprofileが一致しません')
      const outcome=evaluateScenario(payload.data)
      renderScenarioResult(body,payload.data,outcome,record=>{
        log.push({kind:selectedKind,selectedId:record.id,stage:record.stage})
        dialog.dataset.socLog=JSON.stringify(log)
      })
      log.push({kind:selectedKind,status:outcome.status,diagnostics:outcome.diagnostics})
      dialog.dataset.socLog=JSON.stringify(log)
      status.textContent=outcome.status==='ok'?'構造上の関連を確認しました。実行合否は未判定です。':'評価状態 · '+outcome.status
    }catch(error){
      if(requestSequence!==sequence)return
      status.textContent=error.message
      log.push({kind:selectedKind,error:error.message});dialog.dataset.socLog=JSON.stringify(log)
    }
  }
  dialog.querySelector('[data-soc-run]').addEventListener('click',run)
  dialog.querySelector('[data-close]').addEventListener('click',()=>dialog.close())
  button.addEventListener('click',()=>dialog.showModal?.())
  return {run}
}
