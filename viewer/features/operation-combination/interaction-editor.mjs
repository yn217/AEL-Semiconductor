import {createInteractionEditor as createLegacyEditor,stimulusField,interactionDependents} from './interaction-legacy-editor.mjs'

export function interactionLocation(path,componentRef,symbol){
  const instancePath=path.split('/').map(s=>s.trim()).filter(Boolean)
  componentRef=componentRef.trim();symbol=symbol.trim()
  if(!instancePath.length||!componentRef||!symbol)throw Error('観測対象の instance、component、信号を入力してください。')
  return {instancePath,componentRef,symbol}
}

// Renaming a local identifier keeps its references in this candidate coherent.
// Operation/phase IDs and source anchors belong to other records and are untouched.
export function renameInteractionItem(candidate,group,oldId,newId){
  if(oldId===newId)return
  const key=group==='resourceBindings'?'label':'id',items=candidate[group]||[]
  const item=items.find(x=>x[key]===oldId)
  if(!item||typeof newId!=='string'||!newId||items.some(x=>x!==item&&x[key]===newId))
    throw Error('ID は空欄や重複にできません。')
  item[key]=newId
  const replace=(row,field)=>{if(row[field]===oldId)row[field]=newId}
  if(group==='steps'){
    for(const row of [...(candidate.occurrences||[]),...(candidate.expectations||[])])replace(row,'stepRef')
  }else if(group==='occurrences'){
    for(const row of candidate.relations||[])for(const field of ['from','to','fromEnd','toEnd'])replace(row,field)
  }else if(group==='resourceBindings'){
    for(const row of candidate.occurrences||[]){
      replace(row,'resourceLabel')
      if(row.resourceLabels)row.resourceLabels=row.resourceLabels.map(x=>x===oldId?newId:x)
    }
    for(const row of candidate.resourceRelations||[])for(const field of ['leftLabel','rightLabel'])replace(row,field)
  }
}

// Canonical records and legacy preview tables have different contracts.
export function createInteractionEditor(root,raw){
  let active=null,canonical=null
  return {
    load(value,ops){
      const next=value.kind==='InteractionCase'
      if(!active||next!==canonical){
        root.replaceChildren()
        active=next?createCanonicalEditor(root,raw):createLegacyEditor(root,raw)
        canonical=next
      }
      active.load(value,ops)
    },
    read(){if(!active)throw Error('ケースが未読込です。');return active.read()}
  }
}

function createCanonicalEditor(root,raw){
  const node=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n}
  const toggle=node('button','JSON を直接編集'),form=node('fieldset')
  toggle.type='button';root.append(toggle,form)
  let candidate=null,operations={},group='steps',index=0,rawMode=false,flush=()=>{}
  const groups=[['steps','ステップ'],['initialConditions','初期条件'],['occurrences','動作'],['relations','時間関係'],
    ['resourceBindings','資源割当'],['resourceRelations','資源関係'],['expectations','期待値']]
  function field(label,value,kind='text',options=[],target=form){
    const wrap=node('label',label+' '),input=node(kind==='select'?'select':kind==='json'?'textarea':'input')
    if(kind==='select'){
      for(const value of ['',...new Set(options)]){
        const option=node('option',value||'未指定');option.value=value;input.append(option)
      }
    }
    input.value=kind==='json'?JSON.stringify(value??{},null,2):value??''
    if(kind==='json'){input.rows=4;input.style.width='100%'}
    wrap.append(input);target.append(wrap,node('br'))
    const read=()=>kind==='json'?JSON.parse(input.value):kind==='number'?
      (input.value.trim()===''?undefined:Number(input.value)):kind==='list'?
        input.value.split(/[\s,]+/).filter(Boolean):input.value.trim()
    read.input=input
    return read
  }
  function expectationField(value){
    const original=value||{kind:'unknown',reason:'',sourceAnchorRefs:[]}
    const kind=field('期待値の種別',original.kind,'select',['literal','expression','hold','dont_care','undefined','unknown'])
    const details=node('div');form.append(details)
    let refs,reason,text,type,literal,readLiteral=()=>null
    function render(current){
      details.replaceChildren()
      refs=field('原文 ID',current.sourceAnchorRefs||[],'list',[],details)
      if(['undefined','unknown'].includes(kind()))reason=field('理由',current.reason||'','text',[],details)
      if(kind()==='expression')text=field('式',current.text||'','text',[],details)
      if(kind()==='literal'){
        const value=current.value||{type:'text',value:''}
        type=field('値の型',value.type,'select',['bool','integer','bits','text'],details)
        const literalFields=node('div');details.append(literalFields)
        function renderLiteral(v){
          literalFields.replaceChildren()
          literal=field('値',v??'',type()==='bool'?'select':'text',['true','false'],literalFields)
          readLiteral=()=>{
            const value=literal()
            if(type()==='bool'&&!['true','false'].includes(value))throw Error('真偽値を選択してください。')
            return type()==='bool'?value==='true':value
          }
        }
        literal=null;renderLiteral(value.type==='bool'?String(value.value):value.value)
        type.input.onchange=()=>renderLiteral('')
      }
    }
    render(original)
    kind.input.onchange=()=>render({sourceAnchorRefs:refs(),reason:'',text:'',value:{type:'text',value:''}})
    return ()=>{
      const result={kind:kind(),sourceAnchorRefs:refs()}
      if(result.kind==='literal')result.value={type:type(),value:readLiteral()}
      if(result.kind==='expression')result.text=text()
      if(['undefined','unknown'].includes(result.kind))result.reason=reason()
      return result
    }
  }
  function locationField(value){
    const path=field('Instance path（/ 区切り）',value?.instancePath?.join('/')||'')
    const component=field('Component ID',value?.componentRef||'')
    const symbol=field('信号名',value?.symbol||'')
    return ()=>interactionLocation(path(),component(),symbol())
  }
  function resourceLabelsField(value){
    const selected=new Set(value||[]),box=node('fieldset')
    box.append(node('legend','資源ラベル'))
    const options=[...new Set([...(candidate.resourceBindings||[]).map(r=>r.label),...selected])].filter(Boolean)
    const checks=options.map(label=>{
      const wrap=node('label'),check=node('input');check.type='checkbox';check.checked=selected.has(label)
      wrap.append(check,document.createTextNode(label));box.append(wrap);return [label,check]
    })
    if(!options.length)box.append(node('small','先に資源割当を登録してください。'))
    form.append(box)
    return ()=>checks.filter(([,check])=>check.checked).map(([label])=>label)
  }
  function button(label,fn){
    const b=node('button',label);b.type='button';b.onclick=fn;form.append(b);return b
  }
  function draw(){
    form.replaceChildren(node('legend','ケースの構造'))
    const title=field('題名',candidate.title)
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
        readers.stimuli=stimulusField(form,item.stimuli,true)
      }else if(group==='initialConditions'){
        add('id','ID');readers.observable=locationField(item.observable);add('phase','Phase','select',['pre','sample','post'])
        add('domainRef','Clock domain');add('predicateText','条件');add('sourceAnchorRefs','原文 ID','list')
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
        add('transactionLabel','Transaction');readers.resourceLabels=resourceLabelsField(item.resourceLabels)
      }else if(group==='relations'){
        add('kind','関係','select',['same_edge','before','during','overlap','interrupted_by'])
        add('domainRef','Clock domain');add('from','開始動作','select',ids('occurrences'))
        add('to','相手動作','select',ids('occurrences'))
        add('fromEnd','開始側の終端','select',ids('occurrences'));add('toEnd','相手側の終端','select',ids('occurrences'))
        add('minOffset','最小差','number');add('maxOffset','最大差','number')
        add('sourceAnchorRefs','原文 ID','list')
      }else if(group==='resourceBindings'){
        add('label','ラベル');add('resourceRef','資源 ID');add('coordinates','座標（JSON）','json')
      }else if(group==='resourceRelations'){
        const labels=[...(candidate.resourceBindings||[]).map(r=>r.label),item.leftLabel,item.rightLabel].filter(Boolean)
        add('kind','関係','select',['same','distinct','unknown']);add('leftLabel','左の資源','select',labels);add('rightLabel','右の資源','select',labels)
      }else{
        add('id','ID');add('stepRef','ステップ','select',ids('steps'))
        add('phase','Phase','select',['pre','sample','post']);readers.observable=locationField(item.observable)
        readers.expectation=expectationField(item.expectation);add('obligationRefs','義務 ID','list')
      }
    }
    flush=()=>{
      const values=Object.fromEntries(Object.entries(readers).map(([key,read])=>[key,read()]))
      if(item){
        const identity=group==='resourceBindings'?'label':'id'
        if(Object.hasOwn(values,identity)&&values[identity]!==item[identity])
          renameInteractionItem(candidate,group,item[identity],values[identity])
        for(const [key,value] of Object.entries(values)){
          if(value===undefined||value==='')delete item[key]
          else item[key]=value
        }
      }
      candidate.title=title()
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
          steps:{id,edge:0,domainRef:candidate.domainRef,stimuli:[]},
          initialConditions:{id,domainRef:candidate.domainRef,phase:'pre',observable:{},predicateText:'',sourceAnchorRefs:[]},
          occurrences:{id,operationId:Object.keys(operations)[0]||'',phaseId:operations[Object.keys(operations)[0]]?.phases?.[0]?.id||'',stepRef:step},
          relations:{kind:'same_edge',domainRef:candidate.domainRef,from:occ,to:'',minOffset:0,maxOffset:0,sourceAnchorRefs:[]},
          resourceBindings:{label:id,resourceRef:'',coordinates:{}},
          resourceRelations:{kind:'distinct',leftLabel:'',rightLabel:''},
          expectations:{id,stepRef:step,phase:'sample',observable:{},expectation:{kind:'undefined',sourceAnchorRefs:[]},obligationRefs:[]}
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
    load(value,ops){candidate=structuredClone(value);operations=ops;group='steps';index=0
      // Legacy preview tables have a different shape from canonical records.
      const legacy=value.kind!=='InteractionCase'
      rawMode=legacy;toggle.hidden=legacy;raw.parentElement.hidden=!legacy;form.hidden=legacy
      toggle.textContent='JSON を直接編集'
      if(legacy)raw.value=JSON.stringify(candidate,null,2)
      else draw()},
    read(){if(rawMode)return JSON.parse(raw.value);flush();return structuredClone(candidate)}
  }
}
