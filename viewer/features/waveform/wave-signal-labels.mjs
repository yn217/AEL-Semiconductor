/** Short labels retain the end of hierarchy paths. Collisions include the stable signal ID. */
export function waveSignalLabels(signals,max=24){
  if(!Number.isSafeInteger(max)||max<8)throw RangeError('Invalid label width')
  const labels=new Map(), groups=new Map()
  const tail=(name,n)=>{
    const chars=Array.from(String(name||''))
    return chars.length<=n?chars.join(''):'…'+chars.slice(-(n-1)).join('')
  }
  for(const signal of signals){
    const label=tail(signal.name,max)
    if(!groups.has(label))groups.set(label,[])
    groups.get(label).push(signal)
  }
  for(const [label,group] of groups){
    if(group.length===1){labels.set(group[0].id,label);continue}
    // Sorted ordinal is bounded even when an ID itself is very long.
    const ordered=[...group].sort((a,b)=>String(a.id).localeCompare(String(b.id),'en',{numeric:true}))
    ordered.forEach((signal,i)=>{
      const suffix=' #'+(i+1)
      labels.set(signal.id,tail(signal.name,max-Array.from(suffix).length)+suffix)
    })
  }
  // A literal name may itself end in a generated suffix. Resolve globally.
  const used=new Set()
  for(const id of [...labels.keys()].sort((a,b)=>String(a).localeCompare(String(b),'en',{numeric:true}))){
    let label=labels.get(id), n=1
    while(used.has(label)){
      const suffix=' #'+n++
      label=tail(labels.get(id),max-Array.from(suffix).length)+suffix
    }
    labels.set(id,label);used.add(label)
  }
  return labels
}
