export function setupSvOutline(button,{getView,jump,request,session}){
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','RTL 設計単位')
  dialog.innerHTML='<header><strong>RTL 設計単位</strong><button data-close>閉じる</button></header>'+
    '<p role="status"></p><div data-units></div><nav><button data-prev>前へ</button><button data-next>次へ</button></nav>'
  document.body.append(dialog)
  const status=dialog.querySelector('[role=status]'), list=dialog.querySelector('[data-units]')
  const prev=dialog.querySelector('[data-prev]'), next=dialog.querySelector('[data-next]')
  let controller=null, owner=null, offset=0
  const size=50
  const current=()=>{const view=getView();return view&&owner&&view.art===owner.art&&view.hash===owner.hash}
  async function page(start){
    controller?.abort()
    const active=controller=new AbortController()
    offset=start
    list.replaceChildren()
    prev.disabled=next.disabled=true
    status.textContent='設計単位を読み込み中…'
    try{
      const query=new URLSearchParams({artifact:owner.art,hash:owner.hash,start:String(start),size:String(size)})
      const response=await request('/api/v1/sv-outline?'+query,{
        signal:active.signal,headers:{'X-SAEL-Session':session()||''}})
      if(!response.ok)throw Error('設計単位を取得できません。表示版を確認してください。')
      const data=await response.json()
      if(active.signal.aborted)return
      if(!current())throw Error('表示ファイルが変わりました。閉じて開き直してください。')
      status.textContent=data.total ? (start+1)+'–'+Math.min(start+size,data.total)+' / '+data.total : '設計単位なし'
      for(const unit of data.items){
        const item=document.createElement('button')
        item.textContent=unit.name+' · L'+unit.line+':'+unit.column
        item.onclick=()=>{
          if(!current()){status.textContent='表示ファイルが変わりました。';return}
          dialog.close()
          jump(unit.line)
        }
        list.append(item)
      }
      prev.disabled=start===0
      next.disabled=start+size>=data.total
    }catch(error){if(!active.signal.aborted)status.textContent=error.message}
  }
  button.onclick=()=>{
    owner=getView()
    if(!owner)return
    dialog.showModal()
    page(0)
  }
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  dialog.addEventListener('close',()=>{controller?.abort();owner=null})
  prev.onclick=()=>page(Math.max(0,offset-size))
  next.onclick=()=>page(offset+size)
}
