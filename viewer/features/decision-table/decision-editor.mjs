// The form edits a detached candidate. The server validates every saved revision.
export function renameDecisionPartition(table,axis,oldId,newId){
  if(!/^[A-Za-z0-9_.-]+$/.test(newId)||!axis.partitions.some(p=>p.id===oldId))
    throw Error('区分 ID を確認してください。')
  if(oldId===newId)return
  if(axis.partitions.some(p=>p.id===newId))throw Error('区分 ID が重複しています。')
  axis.partitions.find(p=>p.id===oldId).id=newId
  for(const rule of table.rules){
    if(!Object.hasOwn(rule.selector,axis.id))continue
    rule.selector[axis.id]=rule.selector[axis.id].map(id=>id===oldId?newId:id)
  }
}

// Keep partition descriptions and evidence when editing the list of IDs.
// Removing a referenced partition requires editing its rules first.
export function reconcileDecisionPartitions(table,axis,ids){
  if(!ids.length||ids.some(id=>!/^[A-Za-z0-9_.-]+$/.test(id))||new Set(ids).size!==ids.length)
    throw Error('区分 ID は重複のない有効な値を1件以上指定してください。')
  const present=new Set(ids),old=new Map(axis.partitions.map(partition=>[partition.id,partition]))
  for(const rule of table.rules){
    if(!Object.hasOwn(rule.selector,axis.id))continue
    const removed=rule.selector[axis.id].filter(id=>!present.has(id))
    if(removed.length)throw Error('規則 '+rule.id+' が区分 '+removed.join(', ')+
      ' を参照しています。規則を編集するか、区分 ID の改名を使用してください。')
  }
  return ids.map(id=>old.get(id)||{id})
}
// A removed axis or output must not leave dangling rule references.
export function removeDecisionItem(table,group,index){
  const item=table[group]?.[index]
  if(!item)throw Error('削除する項目を確認してください。')
  if((group==='axes'||group==='outputs')&&table[group].length<=1)
    throw Error('条件軸と出力はそれぞれ1件以上必要です。')
  const property=group==='axes'?'selector':group==='outputs'?'expectations':null
  if(property){
    const refs=table.rules.filter(rule=>Object.hasOwn(rule[property],item.id)).map(rule=>rule.id)
    if(refs.length)throw Error('規則 '+refs.join(', ')+' が '+item.id+
      ' を参照しています。先に規則の参照を編集してください。')
  }
  table[group].splice(index,1)
}

export function createDecisionEditor(root, raw) {
  const el=(tag,text)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;return node}
  const mode=el('button','JSON を直接編集'), form=el('fieldset')
  mode.type='button';root.append(mode,form)
  let table=null, group='axes', index=0, rawMode=false, flush=()=>{}
  const field=(label,value,multi=false)=>{
    const wrapper=el('label',label+' '), input=el(multi?'textarea':'input')
    input.value=value??'';if(multi){input.rows=4;input.style.width='100%'}
    wrapper.append(input);form.append(wrapper,el('br'));return input
  }
  const button=(label,fn)=>{
    const b=el('button',label);b.type='button';b.onclick=fn;form.append(b);return b
  }
  const list=text=>text.split(/[\s,]+/).filter(Boolean)
  function rename(item,next){
    const old=item.id
    if(!next)throw Error('ID を入力してください。')
    if(old===next)return
    if(table[group].some(other=>other!==item&&other.id===next))throw Error('ID が重複しています。')
    if(group==='axes'||group==='outputs'){
      const property=group==='axes'?'selector':'expectations'
      for(const rule of table.rules){
        const values=rule[property]
        if(Object.prototype.hasOwnProperty.call(values,old)){
          Object.defineProperty(values,next,{value:values[old],enumerable:true,writable:true,configurable:true})
          delete values[old]
        }
      }
    }
    item.id=next
  }
  function draw(){
    form.replaceChildren()
    const legend=el('legend','候補の構造');form.append(legend)
    const title=field('表の題名',table.title)
    const tabs=el('select');tabs.setAttribute('aria-label','編集対象')
    for(const [key,label] of [['axes','条件軸'],['outputs','出力'],['rules','規則']]){
      const option=el('option',label);option.value=key;tabs.append(option)
    }
    tabs.value=group;form.append(tabs)
    const items=table[group], selector=el('select')
    selector.setAttribute('aria-label','編集する項目')
    items.forEach((item,i)=>{const option=el('option',item.id||String(i+1));option.value=String(i);selector.append(option)})
    selector.value=String(index);form.append(selector,el('br'))
    const item=items[index]
    let readItem=()=>{}
    if(item){
      const id=field('ID',item.id)
      if(group==='axes'){
        const partitions=field('区分 ID（追加・削除、改行またはカンマ区切り）',item.partitions.map(p=>p.id).join('\n'),true)
        const oldPartition=el('select'), newPartition=el('input')
        oldPartition.setAttribute('aria-label','改名する区分')
        newPartition.setAttribute('aria-label','新しい区分 ID')
        newPartition.placeholder='新しい区分 ID'
        for(const partition of item.partitions){
          const option=el('option',partition.id);option.value=partition.id;oldPartition.append(option)
        }
        form.append(oldPartition,newPartition)
        button('区分 ID を改名して規則に反映',()=>{
          const oldId=oldPartition.value, next=newPartition.value.trim()
          try{
            // Apply the current form first so the axis ID and title are kept.
            flush()
            renameDecisionPartition(table,item,oldId,next)
            draw()
          }catch(error){alert(error.message)}
        })
        readItem=()=>{
          const updated=reconcileDecisionPartitions(table,item,list(partitions.value))
          rename(item,id.value.trim());item.partitions=updated
        }
      }else if(group==='outputs'){
        readItem=()=>rename(item,id.value.trim())
      }else{
        const selections=new Map(), expectations=new Map()
        for(const axis of table.axes){
          const label=el('label','条件 '+axis.id+' '), select=el('select')
          select.multiple=true;select.size=Math.min(4,Math.max(2,axis.partitions.length))
          for(const partition of axis.partitions){
            const option=el('option',partition.id);option.value=partition.id
            option.selected=(Object.hasOwn(item.selector,axis.id)?item.selector[axis.id]:[]).includes(partition.id);select.append(option)
          }
          label.append(select);form.append(label,el('br'));selections.set(axis.id,select)
        }
        for(const output of table.outputs){
          expectations.set(output.id,field('期待値 '+output.id+'（JSON、空欄は未指定）',
            Object.hasOwn(item.expectations,output.id)?JSON.stringify(item.expectations[output.id],null,2):'',true))
        }
        const priority=field('優先順位（空欄は未指定）',item.priority)
        const priorityRefs=field('優先順位の原文 ID',item.priorityAnchorRefs.join(', '))
        const refs=field('規則の原文 ID',item.sourceAnchorRefs.join(', '))
        readItem=()=>{
          const selector=Object.create(null),values=Object.create(null)
          for(const [axis,select] of selections){
            const selected=[...select.selectedOptions].map(option=>option.value)
            if(selected.length)selector[axis]=selected
          }
          for(const [output,input] of expectations){
            if(input.value.trim())values[output]=JSON.parse(input.value)
          }
          const p=priority.value.trim()===''?null:Number(priority.value)
          if(p!==null&&!Number.isSafeInteger(p))throw Error('優先順位は整数を入力してください。')
          rename(item,id.value.trim())
          Object.assign(item,{selector,expectations:values,priority:p,
            priorityAnchorRefs:list(priorityRefs.value),sourceAnchorRefs:list(refs.value)})
        }
      }
    }
    flush=()=>{readItem();table.title=title.value.trim()}
    const change=(nextGroup,nextIndex)=>{
      try{flush();group=nextGroup;index=nextIndex;draw()}catch(error){alert(error.message);tabs.value=group;selector.value=String(index)}
    }
    tabs.onchange=()=>change(tabs.value,0)
    selector.onchange=()=>change(group,Number(selector.value))
    button('追加',()=>{
      try{
        flush()
        let n=items.length+1
        while(items.some(item=>item.id==='NEW-'+n))n++
        const id='NEW-'+n
        items.push(group==='axes'?{id,partitions:[{id:'0'}]}:group==='outputs'?{id}:
          {id,selector:{},expectations:{},priority:null,priorityAnchorRefs:[],sourceAnchorRefs:[]})
        index=items.length-1;draw()
      }catch(error){alert(error.message)}
    })
    const remove=button('削除',()=>{
      if(!item||!confirm('この項目を候補から削除しますか。参照が残る場合は保存時に検査されます。'))return
      try{flush();removeDecisionItem(table,group,index);index=Math.max(0,index-1);draw()}catch(error){alert(error.message)}
    })
    remove.disabled=!item
  }
  mode.onclick=()=>{
    try{
      if(rawMode){table=JSON.parse(raw.value);rawMode=false;draw()}
      else{flush();raw.value=JSON.stringify(table,null,2);rawMode=true}
      raw.parentElement.hidden=!rawMode;form.hidden=rawMode
      mode.textContent=rawMode?'構造化フォームに戻る':'JSON を直接編集'
    }catch(error){alert(error.message)}
  }
  return {
    load(value){mode.disabled=false;table=structuredClone(value);group='axes';index=0;rawMode=false
      raw.parentElement.hidden=true;form.hidden=false;mode.textContent='JSON を直接編集';draw()},
    clear(){table=null;flush=()=>{};raw.value='';form.replaceChildren();mode.disabled=true},
    read(){if(rawMode)return JSON.parse(raw.value);flush();return structuredClone(table)}
  }
}
