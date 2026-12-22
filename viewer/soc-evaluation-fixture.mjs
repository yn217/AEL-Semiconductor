// docs/99 8.4 operation scenarios. Pure evaluation of caller-supplied records:
// anything not backed by recorded evidence is returned as unknown, never as a pass.
export const chainStages = Object.freeze(['requirement','rtl','pattern','checker','waveform'])
export const scenarioKinds = Object.freeze([
  'requirement-chain','combination-gap','same-name-instance','profile-change',
  'stale-evidence','diagram-overlay','multi-ip-impact','scale-measurement'
])
const fixedPerformanceFixtures = new Set(['96-fixed'])
const nonEvidence = new Set(['demo','not_run','not_implemented'])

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
  const excluded=records.filter(r=>nonEvidence.has(r.executionStatus))
  const base={excluded:excluded.map(r=>r.id)}
  switch(scenario.kind){
  case 'requirement-chain':{
    const present=new Set(records.filter(r=>!nonEvidence.has(r.executionStatus)).map(r=>r.stage))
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
    if(!scenario.profile)return result('unknown',['no_target_profile'],base)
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
