export function verificationAspectEvidence(context, aspect, limit=12) {
  const pre=Array.isArray(context.preconditions)?context.preconditions:[]
  const stim=Array.isArray(context.stimulus)?context.stimulus:[]
  const expected=Array.isArray(context.expected)?context.expected:[]
  const cap=Math.max(1,Math.min(50,Number.isInteger(limit)?limit:12))
  const facts=[];let count=0
  const add=(label,value)=>{if(value!==undefined&&value!==null&&value!==''){count++;if(facts.length<cap)facts.push(label+' · '+value)}}
  switch(aspect) {
    case 'precondition':
      for(const p of pre)add(p.id,p.text)
      break
    case 'stimulus':
      for(const s of stim)add(s.id,[s.event,s.action,s.repeat!=null?'repeat='+s.repeat:null].filter(Boolean).join(' / '))
      break
    case 'observation':
      for(const c of expected)add(c.id,Array.isArray(c.observables)?c.observables.join(', '):null)
      break
    case 'sample_phase':
    case 'latency':
      for(const c of expected)add(c.id,c.timing)
      break
    case 'oracle':
      for(const c of expected)add(c.id,c.expected)
      break
    case 'handshake':
      for(const c of expected)if(c.stimulusRef)add(c.id,'stimulusRef='+c.stimulusRef)
      break
  }
  if(count>cap)facts.push('ほか '+(count-cap)+' 件')
  return facts
}

// Syntax excerpts remain candidates. No execution counts are inferred from a property.
export function svaAspectEvidence(property,aspect){
  const fields={
    sample_phase:['clock'],reset:['disable'],vacuity:['antecedent','disable'],
    handshake:['antecedent','consequent'],oracle:['consequent','expression'],
    latency:['implication','temporal'],ordering:['implication','temporal'],
    stimulus:['antecedent'],precondition:['antecedent','disable']
  }[aspect]||[]
  function parts(c,prefix='',skipExpression=false){
    return fields.flatMap(key=>{
      if(key==='expression'&&skipExpression)return []
      const value=c?.[key],label=prefix+key
      if(key==='temporal')return Array.isArray(value)?value.filter(v=>v?.span&&typeof v.text==='string')
        .map(v=>({label:prefix+(v.kind||key),text:v.text,span:v.span})):[]
      if(typeof value==='string')return [{label,text:value}]
      return value?.span?[{label,text:value.text,span:value.span}]:[]
    })
  }
  const ref=property?.referencedProperty
  return [...parts(property?.components,'',!!property?.reference),
    ...(ref?parts(ref.components,ref.name+' · '):[])]
}
