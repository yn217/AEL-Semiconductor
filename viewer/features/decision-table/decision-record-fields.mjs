// Edit a detached canonical record while retaining fields the form does not expose.
export function createCanonicalDecisionFields(text){
  const el=(tag,label)=>{const node=document.createElement(tag);if(label!==undefined)node.textContent=label;return node}
  const details=el('details'), summary=el('summary','条件軸・出力・規則を編集'), body=el('fieldset')
  details.append(summary,body)
  let original='', group='axes', index=0, pending=false
  details.hasPending=()=>pending
  const refresh=el('button','候補 JSON から項目を再読込');refresh.type='button'
  refresh.onclick=()=>{if(pending&&!confirm('未反映の入力を破棄しますか？'))return;pending=false;draw()}
  function draw(){
    body.replaceChildren()
    let record
    try{original=text.value;record=JSON.parse(original)}catch{body.append(el('p','JSON を確認してください。'));return}
    const groups=[['axes','条件軸'],['outputs','出力'],['rules','規則']]
    const select=el('select'), itemSelect=el('select'), status=el('p')
    select.setAttribute('aria-label','編集対象');itemSelect.setAttribute('aria-label','編集項目');status.setAttribute('role','status')
    for(const [key,label] of groups){const option=el('option',label);option.value=key;select.append(option)}
    select.value=group;body.append(refresh,select,itemSelect)
    const items=Array.isArray(record[group])?record[group]:[]
    index=Math.min(index,Math.max(0,items.length-1))
    items.forEach((item,i)=>{const option=el('option',item.id||String(i));option.value=String(i);itemSelect.append(option)})
    itemSelect.value=String(index)
    select.onchange=()=>{if(pending&&!confirm('未反映の入力を破棄しますか？')){select.value=group;return}
      pending=false;group=select.value;index=0;draw()}
    itemSelect.onchange=()=>{if(pending&&!confirm('未反映の入力を破棄しますか？')){itemSelect.value=String(index);return}
      pending=false;index=Number(itemSelect.value);draw()}
    const item=items[index]
    if(!item){body.append(status);return}
    const fields=new Map()
    const keys=group==='axes'?['label','observable','domainRef','phase','partitionBasis','partitions','sourceAnchorRefs']:
      group==='outputs'?['label','observable','domainRef','phase','valueDomain','sourceAnchorRefs']:
      ['selector','expectations','priority','priorityAnchorRefs','sourceAnchorRefs']
    for(const key of keys){
      if(!Object.hasOwn(item,key))continue
      const label=el('label',key+' '), input=el('textarea')
      input.rows=typeof item[key]==='object'?4:1;input.style.width='100%'
      input.value=JSON.stringify(item[key],null,2);label.append(input);body.append(label)
      input.oninput=()=>{pending=true;status.textContent='入力を候補 JSON に反映してください。'}
      fields.set(key,input)
    }
    const apply=el('button','入力を候補 JSON に反映');apply.type='button'
    apply.onclick=()=>{
      try{
        if(text.value!==original)throw Error('JSON が変更されています。項目を選び直してください。')
        const changes=Object.fromEntries([...fields].map(([key,input])=>[key,JSON.parse(input.value)]))
        Object.assign(item,changes);text.value=JSON.stringify(record,null,2)
        text.dispatchEvent(new Event('input',{bubbles:true}));original=text.value;pending=false;status.textContent='候補 JSON に反映しました。保存時に検証します。'
      }catch(error){status.textContent=error.message}
    }
    body.append(apply,status)
  }
  details.ontoggle=()=>{if(details.open&&!pending)draw()}
  return details
}
