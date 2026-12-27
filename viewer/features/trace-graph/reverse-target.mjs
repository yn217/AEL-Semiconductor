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
          (row.versionMatches?'':' · 版不一致')));list.append(item)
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
