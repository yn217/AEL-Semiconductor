// Compare only the returned page. Missing width evidence is never a width difference.
const known=value=>value!==null&&value!==undefined&&
  (typeof value==='string'&&value.length>0||typeof value==='number'&&Number.isFinite(value)||typeof value==='boolean')
const directions=new Map([['ArgumentDirection.In','input'],['ArgumentDirection.Out','output'],
  ['ArgumentDirection.InOut','inout'],['ArgumentDirection.Ref','ref']])

export function compareInstanceFields(instances) {
  const fields=new Map()
  const add=(key,kind,index,value)=>{
    if(!fields.has(key))fields.set(key,{key,kind,values:Array.from({length:instances.length},()=>null)})
    fields.get(key).values[index]=value
  }
  instances.forEach((instance,index)=>{
    const bindings=new Map((instance.parameterBindings||[]).map(binding=>[binding.parameterRef,binding]))
    for(const [name,value] of Object.entries(instance.parameters||{})){
      if(bindings.has(name))continue
      add('parameter '+name,'parameter',index,known(value)?{state:'known',text:String(value)}:{state:'unknown'})
    }
    for(const [name,binding] of bindings){
      add('parameter '+name,'parameter',index,binding.resolution==='resolved'&&known(binding.value)?
        {state:'known',text:String(binding.value)}:{state:'unknown'})
      add('parameter source '+name,'parameter',index,known(binding.source)?
        {state:'known',text:String(binding.source)}:{state:'unknown'})
      add('parameter type '+name,'parameter',index,known(binding.typeRef)?
        {state:'known',text:String(binding.typeRef)}:{state:'unknown'})
    }
    for(const port of instance.ports||[]){
      if(!port?.name)continue
      for(const [field,label] of [['width','port width '],['direction','port direction ']]){
        const value=field==='direction'?(directions.get(port[field])??port[field]):port[field]
        const resolved=field==='width'?(typeof value==='number'&&Number.isSafeInteger(value)&&value>0||
          typeof value==='string'&&/^[1-9][0-9]*$/.test(value)):
          ['input','output','inout','ref','interface'].includes(value)
        add(label+port.name,'port',index,resolved?
          {state:'known',text:String(value)}:{state:'unknown'})
      }
    }
  })
  return [...fields.values()].map(row=>{
    const values=row.values.map((value,index)=>value||{
      state:row.kind==='port'&&instances[index].portsTruncated===false&&Array.isArray(instances[index].ports)?
        'absent':'unknown'})
    const knownValues=new Set(values.filter(v=>v.state!=='unknown').map(v=>
      v.state==='absent'?'absent':'known:'+v.text))
    const hasUnknown=values.some(v=>v.state==='unknown')
    return {...row,values,hasUnknown,state:knownValues.size>1?'different':hasUnknown?'unknown':'same'}
  })
}
