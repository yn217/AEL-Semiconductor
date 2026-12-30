export function setupReverseTarget({button,currentTarget,request,openRequirement}){
  const dialog=document.createElement('dialog')
  dialog.className='relation-dialog'
  dialog.setAttribute('aria-label','成果物から関連要求を逆引き')
  const heading=document.createElement('strong');heading.textContent='成果物から関連要求を逆引き'
  const close=document.createElement('button');close.textContent='閉じる';close.onclick=()=>dialog.close()
  const form=document.createElement('form'), label=document.createElement('label'), input=document.createElement('input')
  label.textContent='成果物・パタン・実行結果 ID '
  input.required=true;input.pattern='[A-Z][A-Z0-9_-]*';label.append(input)
  const submit=document.createElement('button');submit.textContent='逆引き';form.append(label,submit)
  const status=document.createElement('p');status.setAttribute('role','status')
  const list=document.createElement('div'), prev=document.createElement('button'), next=document.createElement('button')
  prev.textContent='前へ';next.textContent='次へ'
  dialog.append(heading,close,form,status,list,prev,next);document.body.append(dialog)
  let controller=null, target='', offset=0, total=0
  async function load(start){
    controller?.abort();controller=new AbortController()
    const signal=controller.signal
    status.textContent='取得中…';list.replaceChildren();prev.disabled=true;next.disabled=true
    try{
      const result=await request(target,start,signal)
      if(signal.aborted)return
      offset=start;total=result.total
      status.textContent=target+' · rev '+(result.revision??'未記録')+' · '+result.requirementCount+
        ' 要求 / '+total+' 関連 · '+(total?start+1:0)+'–'+Math.min(start+20,total)
      if(result.contentHash)status.textContent+=' · '+result.contentHash
      for(const row of result.items){
        const item=document.createElement('p'), go=document.createElement('button')
        go.textContent=row.requirement;go.onclick=()=>{dialog.close();openRequirement(row.requirement)}
        item.append(go,document.createTextNode(' · '+row.relation+' · '+row.state+' · '+row.via+
          (row.role?' · '+row.role:'')+(row.versionMatches?'':' · 版不一致')))
        if(row.rationale){const reason=document.createElement('small');reason.textContent=' · '+row.rationale;item.append(reason)}
        list.append(item)
      }
      prev.disabled=start===0;next.disabled=start+20>=total
    }catch(error){if(!signal.aborted)status.textContent=error.message}
  }
  form.onsubmit=event=>{event.preventDefault();target=input.value.trim();load(0)}
  prev.onclick=()=>load(Math.max(0,offset-20));next.onclick=()=>load(offset+20)
  button.onclick=()=>{
    input.value=currentTarget()||'';dialog.showModal()
    if(input.value){target=input.value;load(0)}else input.focus()
  }
  dialog.onclose=()=>{controller?.abort();button.focus()}
}

export function setupReverseSelectionDetails({request,openRequirement}){
  const dialog=document.createElement('dialog');dialog.className='relation-dialog'
  dialog.setAttribute('aria-label','選択範囲の関連根拠')
  const title=document.createElement('strong'),close=document.createElement('button')
  close.textContent='閉じる';close.onclick=()=>dialog.close()
  const status=document.createElement('p'),list=document.createElement('div')
  status.setAttribute('role','status')
  const prev=document.createElement('button'),next=document.createElement('button'),go=document.createElement('button')
  prev.textContent='前へ';next.textContent='次へ';go.textContent='要求を開く'
  dialog.append(title,close,status,list,prev,next,go);document.body.append(dialog)
  let controller=null, owner=null, selection=null, offset=0, beforeOpen=null
  async function load(start){
    controller?.abort();controller=new AbortController()
    const signal=controller.signal
    status.textContent='関連根拠を取得中…';list.replaceChildren();prev.disabled=next.disabled=true
    try{
      const result=await request(owner,selection,start,signal)
      if(signal.aborted)return
      offset=start;status.textContent=result.total+' 件 · '+(result.total?start+1:0)+'–'+Math.min(start+20,result.total)
      for(const row of result.items){
        const p=document.createElement('p'),s=row.span
        p.textContent=[row.anchor,s?'L'+s.startLine+':'+s.startColumn+'–L'+s.endLine+':'+s.endColumn:null,
          row.relation,row.state,row.role,row.indirect?'間接関連':null,row.via,row.rationale].filter(Boolean).join(' · ')
        list.append(p)
      }
      prev.disabled=start===0;next.disabled=start+20>=result.total
    }catch(error){if(!signal.aborted)status.textContent=error.message}
  }
  prev.onclick=()=>load(Math.max(0,offset-20));next.onclick=()=>load(offset+20)
  go.onclick=()=>{const id=owner;dialog.close();beforeOpen?.();openRequirement(id)}
  dialog.onclose=()=>controller?.abort()
  return (id,range,closePrevious=null)=>{
    owner=id;selection=range;beforeOpen=closePrevious;title.textContent=id+' · 選択範囲の関連根拠'
    dialog.showModal();void load(0)
  }
}

export function setupForwardTarget({button,currentRequirement,request,openTarget}){
  const dialog=document.createElement('dialog');dialog.className='relation-dialog'
  dialog.setAttribute('aria-label','要求の関連成果物')
  const heading=document.createElement('strong');heading.textContent='要求の関連成果物'
  const close=document.createElement('button');close.textContent='閉じる';close.onclick=()=>dialog.close()
  const status=document.createElement('p');status.setAttribute('role','status')
  const list=document.createElement('div'), prev=document.createElement('button'), next=document.createElement('button')
  prev.textContent='前へ';next.textContent='次へ';dialog.append(heading,close,status,list,prev,next)
  document.body.append(dialog)
  let controller=null, requirement=null, offset=0
  async function load(start){
    controller?.abort();controller=new AbortController()
    const signal=controller.signal
    status.textContent='取得中…';list.replaceChildren();prev.disabled=true;next.disabled=true
    try{
      const result=await request(requirement,start,signal)
      if(signal.aborted)return
      offset=start
      status.textContent=requirement+' · '+result.targetCount+' 成果物 / '+result.total+' 関連 · '+
        (result.total?start+1:0)+'–'+Math.min(start+20,result.total)
      for(const row of result.items){
        const item=document.createElement('p'), go=document.createElement('button')
        go.textContent=row.category+' · '+row.target+' · rev '+(row.revision??'未記録')
        go.disabled=!!row.anchor&&!row.anchorValid || !row.anchor&&!['pattern','spec','rtl','sva','checker','test','coverage','log'].includes(row.category)
        go.onclick=()=>{dialog.close();openTarget(row,requirement)}
        item.append(go,document.createTextNode(' · '+row.state+' · '+row.via+
          (row.role?' · '+row.role:'')+(row.versionMatches?'':' · 版不一致')+
          (row.anchor&&!row.anchorValid?' · 原文未解決':'')))
        if(row.rationale){const reason=document.createElement('small');reason.textContent=' · '+row.rationale;item.append(reason)}
        if(row.result){const result=document.createElement('small');result.textContent=' · '+Object.entries(row.result)
          .filter(([,v])=>v!=null).map(([k,v])=>k+'='+v).join(' / ');item.append(result)}
        list.append(item)
      }
      prev.disabled=start===0;next.disabled=start+20>=result.total
    }catch(error){if(!signal.aborted)status.textContent=error.message}
  }
  button.onclick=()=>{requirement=currentRequirement();dialog.showModal();load(0)}
  prev.onclick=()=>load(Math.max(0,offset-20));next.onclick=()=>load(offset+20)
  dialog.onclose=()=>{controller?.abort();button.focus()}
}
