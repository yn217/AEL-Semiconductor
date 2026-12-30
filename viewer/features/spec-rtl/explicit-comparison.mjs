// Explicit review inputs only. This does not prove RTL equivalence.
export function compareExplicitAspect(aspect,spec,rtl){
  const fields=aspect==='width'?['width','signed','state','extension','truncation']:
    aspect==='timing'?['clock','phase','latency','assignment','timing']:
    aspect==='clock_reset'?['clock','reset','polarity','synchrony','domain']:
    ['expression','condition','value','scope']
  const a=spec&&typeof spec==='object'&&!Array.isArray(spec)?spec:{}
  const b=rtl&&typeof rtl==='object'&&!Array.isArray(rtl)?rtl:{}
  return fields.map(field=>{
    const left=a[field]??null,right=b[field]??null
    const scalar=v=>['string','number','boolean'].includes(typeof v)&&v!==''
    return {field,left,right,state:!scalar(left)||!scalar(right)?'UNKNOWN':
      typeof left===typeof right&&left===right?'MATCH_CANDIDATE':'MISMATCH_CANDIDATE'}
  })
}

// Populate only fields explicitly recorded on the selected requirement.
// RTL values remain independent and are never inferred from the specification.
export function explicitRequirementValues(aspect,requirement){
  if(!requirement)return {}
  const rows=Array.isArray(requirement.acceptance)?requirement.acceptance:[]
  const selected=requirement.selectedFieldId
  const row=selected?rows.find(r=>r.id===selected):rows.length===1?rows[0]:null
  if(aspect==='scope'){
    const condition=requirement.applicability?.condition
    return typeof condition==='string'&&condition?{scope:condition}:{}
  }
  if(!row)return {}
  const field={guard:['condition','condition'],effect:['value','expected'],
    exception:['expression','exceptions'],priority:['expression','priority']}[aspect]
  if(field&&row[field[1]]!=null)return {[field[0]]:row[field[1]]}
  if(['timing','width','clock_reset'].includes(aspect)){
    const value=row[{timing:'timing',width:'width',clock_reset:'clockReset'}[aspect]]
    if(value&&typeof value==='object'&&!Array.isArray(value))return {...value}
    if(aspect==='timing'&&typeof value==='string')return {timing:value}
    if(aspect==='width'&&typeof value==='number')return {width:value}
  }
  return {}
}
