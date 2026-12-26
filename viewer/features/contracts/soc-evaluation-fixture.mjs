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
  return domains.size>1&&records.some(r=>r.clockDomain&&!r.bridgeRef)
}

export function evaluateScenario(scenario){
  if(!scenario||!scenarioKinds.includes(scenario.kind))return result('unsupported',['unknown_scenario_kind'])
  const records=Array.isArray(scenario.records)?scenario.records:[]
  if(!records.length)return result('unknown',['no_records'])
  const mixed=mixedContext(records)
  if(mixed)return result('rejected',[mixed])
  const excluded=records.filter(isNonEvidence)
  const base={excluded:excluded.map(r=>r.id)}
  switch(scenario.kind){
  case 'requirement-chain':{
    const present=new Set(records.filter(r=>!isNonEvidence(r)).map(r=>r.stage))
    const missing=chainStages.filter(s=>!present.has(s))
    if(clockMix(records))return result('rejected',['clock_domain_mixed'],base)
    return missing.length?result('unknown',missing.map(s=>`missing_${s}`),base):result('ok',[],base)
  }
  case 'combination-gap':{
    const cells=records.filter(r=>r.stage==='cell')
    if(!cells.length)return result('unknown',['no_cell'],base)
    const gaps=cells.filter(r=>!r.patternRef&&!r.gapRef)
    return gaps.length?result('unknown',['cell_without_pattern_or_gap'],{...base,cells:gaps.map(r=>r.id)}):result('ok',[],base)
  }
  case 'same-name-instance':{
    const paths=new Set(records.map(r=>r.instancePath))
    if(paths.has(undefined)||paths.has(''))return result('unknown',['missing_instance_path'],base)
    return paths.size<2?result('unknown',['single_instance'],base):result('ok',[],{...base,instances:[...paths]})
  }
  case 'profile-change':
    if(!scenario.profile||scenario.profile===unspecified)return result('unknown',['no_target_profile'],base)
    return records.some(r=>r.profile!==scenario.profile)
      ?result('rejected',['profile_differs_from_target'],base):result('ok',[],base)
  case 'stale-evidence':{
    const current=scenario.currentVersion
    if(!current)return result('unknown',['no_current_version'],base)
    const stale=records.filter(r=>r.version!==current)
    return stale.length?result('stale',['evidence_version_old'],{...base,stale:stale.map(r=>r.id)}):result('ok',[],base)
  }
  case 'diagram-overlay':{
    const bad=records.filter(r=>!r.sourceAnchor)
    return bad.length?result('unknown',['overlay_without_anchor'],{...base,missing:bad.map(r=>r.id)}):result('ok',[],base)
  }
  case 'multi-ip-impact':{
    const ips=new Set(records.map(r=>r.ip).filter(Boolean))
    return ips.size<2?result('unknown',['fewer_than_two_ips'],base):result('ok',[],{...base,ips:[...ips]})
  }
  case 'scale-measurement':{
    if(fixedPerformanceFixtures.has(scenario.fixtureId))return result('rejected',['mixed_with_fixed_96_data'],base)
    const m=scenario.measurement
    if(!m||!Number.isFinite(m.records)||m.records<=0)return result('unknown',['no_measurement'],base)
    return result('ok',[],{...base,scale:m.records})
  }
  }
}

export function renderScenarioResult(host,scenario,outcome){
  host.replaceChildren()
  const box=document.createElement('section')
  box.dataset.socScenario=scenario?.kind||''
  box.dataset.socStatus=outcome.status
  box.dataset.socDiagnostics=outcome.diagnostics.join(',')
  box.dataset.socRecords=String((scenario?.records||[]).length)
  box.textContent=`${scenario?.kind||'-'}: ${outcome.status}${outcome.diagnostics.length?' ('+outcome.diagnostics.join(', ')+')':''}`
  const list=document.createElement('ul')
  for(const record of scenario?.records||[]){
    const item=document.createElement('li')
    item.dataset.socRecord=record.id||''
    item.textContent=[record.id,record.stage,record.instancePath,record.ip,record.clockDomain,
      record.executionStatus].filter(Boolean).join(' · ')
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
      renderScenarioResult(body,payload.data,outcome)
      log.push({kind:selectedKind,status:outcome.status,diagnostics:outcome.diagnostics})
      dialog.dataset.socLog=JSON.stringify(log)
      status.textContent='完了'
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
