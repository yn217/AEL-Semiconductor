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
    const leftKey=explicitValueKey(left), rightKey=explicitValueKey(right)
    return {field,left,right,state:leftKey===null||rightKey===null?'UNKNOWN':
      leftKey===rightKey?'MATCH_CANDIDATE':'MISMATCH_CANDIDATE'}
  })
}

// Compare recorded JSON values without losing order in lists (e.g. priority).
// Object key order is immaterial. Missing or nested unknown values remain unknown.
function explicitValueKey(value,depth=0){
  if(depth>16||value==null||value==='')return null
  if(typeof value==='string'||typeof value==='boolean'||
      (typeof value==='number'&&Number.isFinite(value)))return JSON.stringify(value)
  if(Array.isArray(value)){
    const items=value.map(v=>explicitValueKey(v,depth+1))
    return items.includes(null)?null:'['+items.join(',')+']'
  }
  if(typeof value==='object'&&Object.getPrototypeOf(value)===Object.prototype){
    const keys=Object.keys(value).sort()
    const items=keys.map(k=>[k,explicitValueKey(value[k],depth+1)])
    return items.some(([,v])=>v===null)?null:'{'+items.map(([k,v])=>JSON.stringify(k)+':'+v).join(',')+'}'
  }
  return null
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
