// Identify local references before deleting a step, occurrence or resource.
export function interactionDependents(candidate,group,id){
  if(!id)return []
  const refs=[]
  const add=(kind,row,index)=>refs.push(kind+' '+(row.id||row.label||'#'+(index+1)))
  if(group==='steps'){
    for(const [kind,rows] of [['動作',candidate.occurrences],['期待値',candidate.expectations]])
      (rows||[]).forEach((row,i)=>{if(row.stepRef===id)add(kind,row,i)})
  }else if(group==='occurrences'){
    (candidate.relations||[]).forEach((row,i)=>{
      if(['from','to','fromEnd','toEnd'].some(key=>row[key]===id))add('時間関係',row,i)
    })
  }else if(group==='resourceBindings'){
    (candidate.occurrences||[]).forEach((row,i)=>{
      if(row.resourceLabel===id||row.resourceLabels?.includes(id))add('動作',row,i)
    })
    const resourceRelations=candidate.resourceRelations||[]
    resourceRelations.forEach((row,i)=>{
      if(row.leftLabel===id||row.rightLabel===id)add('資源関係',row,i)
    })
  }
  return refs
}

// Edit one detached interaction case. Core validates references on save.
export function createInteractionEditor(root,raw){
  const node=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n}
  const toggle=node('button','JSON を直接編集'),form=node('fieldset')
  toggle.type='button';root.append(toggle,form)
  let candidate=null,operations={},group='steps',index=0,rawMode=false,flush=()=>{}
  const groups=[['steps','ステップ'],['occurrences','動作'],['relations','時間関係'],
    ['resourceBindings','資源割当'],['resourceRelations','資源関係'],['expectations','期待値']]
  function field(label,value,kind='text',options=[]){
    const wrap=node('label',label+' '),input=node(kind==='select'?'select':kind==='json'?'textarea':'input')
    if(kind==='select'){
      for(const value of ['',...new Set(options)]){
        const option=node('option',value||'未指定');option.value=value;input.append(option)
      }
    }
    input.value=kind==='json'?JSON.stringify(value??{},null,2):value??''
    if(kind==='json'){input.rows=4;input.style.width='100%'}
    wrap.append(input);form.append(wrap,node('br'))
    const read=()=>kind==='json'?JSON.parse(input.value):kind==='number'?
      (input.value.trim()===''?undefined:Number(input.value)):kind==='list'?
        input.value.split(/[\s,]+/).filter(Boolean):input.value.trim()
    read.input=input
    return read
  }
  function button(label,fn){
    const b=node('button',label);b.type='button';b.onclick=fn;form.append(b);return b
  }
  function draw(){
    form.replaceChildren(node('legend','ケースの構造'))
    const title=field('題名',candidate.title),initial=field('初期条件',candidate.initial)
    const tabs=node('select')
    for(const [key,label] of groups){const o=node('option',label);o.value=key;tabs.append(o)}
    tabs.value=group;form.append(tabs)
    const items=candidate[group]??(candidate[group]=[]),select=node('select')
    items.forEach((item,i)=>{const o=node('option',item.id||item.label||'#'+(i+1));o.value=String(i);select.append(o)})
    select.value=String(index);form.append(select,node('br'))
    const item=items[index],readers={}
    const ids=key=>(candidate[key]||[]).map(x=>x.id)
    const add=(key,label,kind='text',options=[])=>readers[key]=field(label,item[key],kind,options)
    if(item){
      if(group==='steps'){
        add('id','ID');add('edge','Edge','number');add('domainRef','Clock domain')
        readers.stimuli=stimulusField(form,item.stimuli)
      }else if(group==='occurrences'){
        add('id','ID')
        const operation=add('operationId','動作','select',Object.keys(operations)).input
        const phasesFor=id=>(operations[id]?.phases||[]).map(p=>p.id)
        const phase=add('phaseId','Phase','select',phasesFor(item.operationId)).input
        operation.onchange=()=>{
          const previous=phase.value,choices=phasesFor(operation.value)
          phase.replaceChildren()
          for(const value of ['',...choices]){
            const option=node('option',value||'未指定');option.value=value;phase.append(option)
          }
          phase.value=choices.includes(previous)?previous:''
        }
        add('stepRef','ステップ','select',ids('steps'))
        add('transactionRef','Transaction')
        add('resourceLabel','資源ラベル','select',[...(candidate.resourceBindings||[]).map(r=>r.label),item.resourceLabel].filter(Boolean))
      }else if(group==='relations'){
        add('kind','関係','select',['same_edge','before','during','overlap','interrupted_by'])
        add('domainRef','Clock domain');add('from','開始動作','select',ids('occurrences'))
        add('to','相手動作','select',ids('occurrences'))
        add('fromEnd','開始側の終端','select',ids('occurrences'));add('toEnd','相手側の終端','select',ids('occurrences'))
        add('minOffset','最小差','number');add('maxOffset','最大差','number')
      }else if(group==='resourceBindings'){
        add('label','ラベル');add('resourceRef','資源 ID');add('coordinates','座標（JSON）','json')
      }else if(group==='resourceRelations'){
        const labels=[...(candidate.resourceBindings||[]).map(r=>r.label),item.leftLabel,item.rightLabel].filter(Boolean)
        add('kind','関係','select',['same','distinct','unknown']);add('leftLabel','左の資源','select',labels);add('rightLabel','右の資源','select',labels)
      }else{
        add('id','ID');add('stepRef','ステップ','select',ids('steps'))
        add('phase','Phase','select',['pre','sample','post']);add('observable','観測対象')
        add('value','期待値');add('sourceAnchorRefs','原文 ID','list')
      }
    }
    flush=()=>{
      const values=Object.fromEntries(Object.entries(readers).map(([key,read])=>[key,read()]))
      if(item){
        for(const [key,value] of Object.entries(values)){
          if(key==='value'&&group==='expectations')item[key]=value
          else if(value===undefined||value==='')delete item[key]
          else item[key]=value
        }
      }
      candidate.title=title();candidate.initial=initial()
    }
    const move=(nextGroup,nextIndex)=>{
      try{flush();group=nextGroup;index=nextIndex;draw()}
      catch(error){alert(error.message);tabs.value=group;select.value=String(index)}
    }
    tabs.onchange=()=>move(tabs.value,0)
    select.onchange=()=>move(group,Number(select.value))
    button('項目を追加',()=>{
      try{
        flush()
        const step=ids('steps')[0]||'',occ=ids('occurrences')[0]||''
        let n=items.length+1
        while(items.some(x=>x.id==='NEW-'+n))n++
        const id='NEW-'+n
        const defaults={
          steps:{id,edge:0,domainRef:'CLK',stimuli:{}},
          occurrences:{id,operationId:Object.keys(operations)[0]||'',phaseId:'request',stepRef:step},
          relations:{kind:'same_edge',domainRef:'CLK',from:occ,to:'',minOffset:0,maxOffset:0},
          resourceBindings:{label:id,resourceRef:'',coordinates:{}},
          resourceRelations:{kind:'distinct',leftLabel:'',rightLabel:''},
          expectations:{id,stepRef:step,phase:'sample',observable:'',value:'',sourceAnchorRefs:[]}
        }
        items.push(defaults[group]);index=items.length-1;draw()
      }catch(error){alert(error.message)}
    })
    const remove=button('項目を削除',()=>{
      if(!item)return
      try{
        flush()
        const refs=interactionDependents(candidate,group,item[group==='resourceBindings'?'label':'id'])
        if(refs.length){alert('先に参照を変更してください。\n'+refs.join('\n'));return}
        if(!confirm('項目を候補から削除しますか。'))return
        items.splice(index,1);index=Math.max(0,index-1);draw()
      }catch(error){alert(error.message)}
    })
    remove.disabled=!item
    if(item){
      const refs=interactionDependents(candidate,group,item[group==='resourceBindings'?'label':'id'])
      if(refs.length)form.append(node('small','参照元 · '+refs.join(' / ')))
    }
  }
  toggle.onclick=()=>{
    try{
      if(rawMode){candidate=JSON.parse(raw.value);rawMode=false;draw()}
      else{flush();raw.value=JSON.stringify(candidate,null,2);rawMode=true}
      raw.parentElement.hidden=!rawMode;form.hidden=rawMode
      toggle.textContent=rawMode?'構造化フォームに戻る':'JSON を直接編集'
    }catch(error){alert(error.message)}
  }
  return {
    load(value,ops){candidate=structuredClone(value);operations=ops;group='steps';index=0;rawMode=false
      raw.parentElement.hidden=true;form.hidden=false;toggle.textContent='JSON を直接編集';draw()},
    read(){if(rawMode)return JSON.parse(raw.value);flush();return structuredClone(candidate)}
  }
}
// Edit the recorded input stimuli without inventing missing signal values.
export function parseStimulusLiteral(type,text){
  if(type==='bool'&&['true','false'].includes(text))return {type,value:text==='true'}
  if(type==='integer'&&/^(0|-?[1-9][0-9]*)$/.test(text))return {type,value:text}
  if(type==='bits'&&/^[01xz]+$/.test(text))return {type,value:text}
  if(type==='text')return {type,value:text}
  throw Error('刺激値の型と値を確認してください。')
}

export function stimulusField(form,value,canonical=false){
  const node=(tag,text)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;return el}
  const box=node('fieldset');box.append(node('legend','入力刺激'));form.append(box)
  const rows=[]
  const input=(row,label,value,options=null)=>{
    const wrap=node('label',label+' '),el=node(options?'select':'input')
    if(options)for(const option of options){const o=node('option',option||'未指定');o.value=option;el.append(o)}
    el.value=value??'';wrap.append(el);row.append(wrap);return el
  }
  function add(item={}){
    const row=node('div');box.append(row)
    const fields=canonical?{
      id:input(row,'刺激 ID',item.id),path:input(row,'Instance path（/ 区切り）',item.observable?.instancePath?.join('/')),
      component:input(row,'Component',item.observable?.componentRef),symbol:input(row,'信号',item.observable?.symbol),
      phase:input(row,'Phase',item.phase,['','pre','sample']),
      type:input(row,'型',item.value?.type,['','bool','integer','bits','text']),
      value:input(row,'値',item.value?.value===undefined?'':String(item.value.value))
    }:{symbol:input(row,'信号',item.symbol),value:input(row,'値',item.value)}
    const remove=node('button','削除');remove.type='button';row.append(remove)
    const entry={row,fields,removed:false};rows.push(entry)
    remove.onclick=()=>{entry.removed=true;row.hidden=true}
  }
  if(canonical){for(const item of value||[])add(item)}
  else for(const [symbol,v] of Object.entries(value||{}))add({symbol,value:v})
  const append=node('button','刺激を追加');append.type='button';box.append(append);append.onclick=()=>add()
  return ()=>{
    const active=rows.filter(r=>!r.removed), seen=new Set()
    const unique=(key)=>{if(!key||seen.has(key))throw Error('刺激の ID または信号名が空欄か重複しています。');seen.add(key)}
    if(!canonical)return Object.fromEntries(active.map(({fields:f})=>{
      const symbol=f.symbol.value.trim();unique(symbol);return [symbol,f.value.value]
    }))
    return active.map(({fields:f})=>{
      const id=f.id.value.trim(),instancePath=f.path.value.split('/').map(s=>s.trim()).filter(Boolean)
      const componentRef=f.component.value.trim(),symbol=f.symbol.value.trim(),phase=f.phase.value
      unique(id)
      if(!instancePath.length||!componentRef||!symbol||!['pre','sample'].includes(phase))throw Error('刺激の観測対象と Phase を入力してください。')
      const text=f.type.value==='text'?f.value.value:f.value.value.trim()
      return {id,observable:{instancePath,componentRef,symbol},phase,value:parseStimulusLiteral(f.type.value,text)}
    })
  }
}
