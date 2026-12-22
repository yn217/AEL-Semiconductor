// Draws the Core-built register map view; no address/field rules are decided here.
export function bandColumns(band){
  return (band||[]).map(c=>({label:c.kind==='field'?c.fields[0]:c.kind==='conflict'?c.fields.join('/'):'unspecified',
    span:c.width,msb:c.msb,lsb:c.lsb,kind:c.kind}))
}
export function selectField(view,registerId,fieldName){
  const reg=view&&view.registers&&view.registers[registerId]
  const field=reg&&reg.fields.find(f=>f.name===fieldName)
  if(!field)return null
  const links={}
  for(const k of ['rtl','ral','fw','spec'])links[k]=reg.links[k]
  return {registerId,field:field.name,anchorRef:field.anchorRef,links,
    mirror:reg.values.mirror,actual:reg.values.actual}
}
export function valueText(v,radix){
  return !v||!v.known?'unknown':radix==='dec'?String(v.value):'0x'+v.value.toString(16).toUpperCase()
}
