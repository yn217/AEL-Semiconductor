// Keep long identifiers distinguishable within the displayed page.
export function distinctLabels(values,max=36){
  if(!Number.isSafeInteger(max)||max<12)throw RangeError('Invalid label width')
  const unique=[...new Set(values)], labels=new Map(), groups=new Map()
  function abbreviated(value){
    const chars=Array.from(value)
    if(chars.length<=max)return value
    const left=Math.ceil((max-1)/2),right=max-1-left
    return chars.slice(0,left).join('')+'…'+chars.slice(-right).join('')
  }
  function hash(value){
    let h=2166136261
    for(let i=0;i<value.length;i++)h=Math.imul(h^value.charCodeAt(i),16777619)>>>0
    return h.toString(16).padStart(8,'0')
  }
  for(const value of unique){
    const label=abbreviated(value)
    if(!groups.has(label))groups.set(label,[])
    groups.get(label).push(value)
  }
  for(const [label,group] of groups){
    if(group.length===1){labels.set(group[0],label);continue}
    const hashes=new Map()
    for(const value of group){
      const code=hash(value)
      if(!hashes.has(code))hashes.set(code,[])
      hashes.get(code).push(value)
    }
    for(const [code,items] of hashes){
      items.sort()
      items.forEach((value,i)=>{
        const suffix=' ['+code+(items.length>1?'-'+(i+1):'')+']'
        const room=max-Array.from(suffix).length
        labels.set(value,suffix.trimStart()+' '+Array.from(value).slice(0,Math.max(1,room-1)).join(''))
      })
    }
  }
  // A literal identifier may equal an abbreviation. Preserve full identity if
  // a generated label also collides with another generated or literal label.
  const reverse=new Map()
  for(const [value,label] of labels){
    if(!reverse.has(label))reverse.set(label,[])
    reverse.get(label).push(value)
  }
  for(const group of reverse.values())if(group.length>1)
    for(const value of group)labels.set(value,value)
  return labels
}
