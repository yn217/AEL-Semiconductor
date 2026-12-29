// Explicit review inputs only. This does not prove RTL equivalence.
export function compareExplicitAspect(aspect,spec,rtl){
  const fields=aspect==='width'?['width','signed','state','extension','truncation']:
    aspect==='timing'?['clock','phase','latency','assignment']:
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
