// Handoff describes the approved plan only. It never asserts implementation or execution.
export function patternHandoff(pattern,{profileId,dirty=false,obligations={}}={}){
  const issues=[]
  if(!pattern)return {ready:false,issues:['パタン未選択'],package:null}
  if(dirty)issues.push('未保存の変更')
  if(pattern.lifecycle!=='approved')issues.push('計画の承認未確認')
  if(!profileId||!pattern.profiles?.includes(profileId))issues.push('Profile 未一致')
  const known=value=>typeof value==='string'&&value.trim()!==''&&!/^(TBD|TBC|TODO|未定|未確定|未判定|未記録)$/i.test(value.trim())
  if(!Array.isArray(pattern.preconditions??[])||!(pattern.preconditions||[]).every(p=>known(p?.text)))
    issues.push('前提条件が未確定')
  const steps=new Map((pattern.stimulus||[]).map(s=>[s.id,s]))
  if(steps.size!==(pattern.stimulus||[]).length)issues.push('刺激 ID が重複')
  if(new Set((pattern.expected||[]).map(c=>c.id)).size!==(pattern.expected||[]).length)
    issues.push('チェックポイント ID が重複')
  const checkpoints=(pattern.expected||[]).map(c=>{
    const missing=[]
    if(!steps.has(c.stimulusRef))missing.push('刺激参照')
    if(!known(c.expected))missing.push('期待値')
    if(!known(c.timing))missing.push('観測時点')
    if(!c.observables?.length||!c.observables.every(known))missing.push('観測対象')
    if(!c.obligationRefs?.length)missing.push('義務参照')
    for(const id of c.obligationRefs||[]){
      const ob=obligations[id]
      if(!ob||ob.applicability!=='applicable'||ob.lifecycle!=='approved'||ob.profileId!==profileId)
        missing.push('義務要確認 '+id)
    }
    if(missing.length)issues.push(c.id+' · '+missing.join(' / '))
    return structuredClone(c)
  })
  if(!steps.size||!checkpoints.length)issues.push('刺激または期待が未登録')
  for(const s of steps.values())if(!known(s.event)||!known(s.action)||!Number.isSafeInteger(s.repeat)||s.repeat<=0)
    issues.push(s.id+' · 刺激未確定')
  const ready=issues.length===0
  return {ready,issues,package:ready?{kind:'VerificationPlanHandoff',patternId:pattern.id,
    revision:pattern.revision,profileId,requirements:[...(pattern.requirements||[])],
    preconditions:structuredClone(pattern.preconditions||[]),stimulus:structuredClone([...steps.values()]),
    expected:checkpoints,implementation:'unverified',execution:'not_run'}:null}
}
