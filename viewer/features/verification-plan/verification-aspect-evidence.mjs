export function verificationAspectEvidence(context, aspect, limit=12) {
  const pre=Array.isArray(context.preconditions)?context.preconditions:[]
  const stim=Array.isArray(context.stimulus)?context.stimulus:[]
  const expected=Array.isArray(context.expected)?context.expected:[]
  const facts=[]
  const add=(label,value)=>{if(value!==undefined&&value!==null&&value!=='')facts.push(label+' · '+value)}
  switch(aspect) {
    case 'precondition':
      for(const p of pre)add(p.id,p.text)
      break
    case 'stimulus':
    case 'ordering':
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
    case 'comparison_mask':
    case 'unknown_values':
    case 'transaction_id':
      for(const c of expected)add(c.id,c.expected)
      break
    case 'handshake':
      for(const c of expected)if(c.stimulusRef)add(c.id,'stimulusRef='+c.stimulusRef)
      break
  }
  const cap=Math.max(1,Math.min(50,Number.isInteger(limit)?limit:12))
  return facts.length>cap?[...facts.slice(0,cap),'ほか '+(facts.length-cap)+' 件']:facts
}
