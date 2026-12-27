// Compare recorded fields only. Equality here does not establish semantic equivalence.
function fields(pattern){
  const steps=pattern.stimulus||[]
  const positions=new Map(steps.map((s,i)=>[s.id,i]))
  return {
    preconditions:(pattern.preconditions||[]).map(p=>p.text??null),
    stimulus:steps.map(s=>[s.event??null,s.action??null,s.repeat??null]),
    expected:(pattern.expected||[]).map(c=>[
      positions.has(c.stimulusRef)?positions.get(c.stimulusRef):['unresolved',c.stimulusRef??null],
      c.timing??null,c.expected??null]),
    observables:(pattern.expected||[]).map(c=>c.observables||[]),
    obligations:(pattern.expected||[]).map(c=>[...(c.obligationRefs||[])].sort()),
  }
}

export function comparePatterns(left,right){
  const a=fields(left),b=fields(right)
  return Object.keys(a).map(field=>({field,equal:JSON.stringify(a[field])===JSON.stringify(b[field]),
    left:a[field],right:b[field]}))
}

export function relatedPatternCandidates(draft,patterns,limit=20){
  const refs=new Set((draft.expected||[]).flatMap(c=>c.obligationRefs||[]))
  if(!refs.size)return []
  return patterns.filter(p=>p.id!==draft.id&&(p.expected||[]).some(c=>
    (c.obligationRefs||[]).some(id=>refs.has(id))))
    .slice(0,limit)
    .map(pattern=>({pattern,comparison:comparePatterns(draft,pattern)}))
}
