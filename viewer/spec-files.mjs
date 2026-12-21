// Browse the artifacts referenced by one requirement without loading all anchors.
export function setupSpecFiles({button,endpoint,getOwner,choose,request=fetch}){
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','関連仕様ファイル')
  dialog.innerHTML=`<header><strong>関連仕様ファイル</strong><button data-close>閉じる</button></header>
    <form><label>パス・ID <input type="search" maxlength="128"></label><button>検索</button></form>
    <p role="status"></p><div data-results></div>
    <nav><button data-prev>前へ</button><button data-next>次へ</button></nav>`
  document.body.append(dialog)
  const part=selector=>dialog.querySelector(selector)
  let controller=null,owner=null,start=0,query=''
  const stop=()=>{controller?.abort();controller=null}
  async function load(offset=0){
    stop();controller=new AbortController()
    const signal=controller.signal
    start=offset
    part('[data-results]').replaceChildren()
    part('[data-prev]').disabled=part('[data-next]').disabled=true
    part('[role=status]').textContent='取得中…'
    try{
      const response=await request(endpoint+owner+'?'+new URLSearchParams({start:String(start),q:query}),{signal})
      if(!response.ok)throw Error('関連仕様ファイルを取得できません。')
      const page=await response.json()
      if(signal.aborted||!dialog.open)return
      part('[role=status]').textContent=owner+' · '+page.total+' ファイル'
      for(const file of page.items){
        const row=document.createElement('p'), link=document.createElement('button')
        link.textContent=file.path+' · '+file.id+' · '+file.count+' 範囲'
        link.onclick=()=>{if(getOwner()===owner){dialog.close();choose(owner,file)}}
        row.append(link);part('[data-results]').append(row)
      }
      part('[data-prev]').disabled=start===0
      part('[data-next]').disabled=start+50>=page.total
    }catch(error){if(!signal.aborted)part('[role=status]').textContent=error.message}
  }
  button.onclick=()=>{
    owner=getOwner()
    if(!owner)return
    query='';part('input').value=''
    dialog.showModal();load()
  }
  part('[data-close]').onclick=()=>dialog.close()
  dialog.addEventListener('close',stop)
  part('form').onsubmit=event=>{event.preventDefault();query=part('input').value.trim();load()}
  part('[data-prev]').onclick=()=>load(Math.max(0,start-50))
  part('[data-next]').onclick=()=>load(start+50)
  return dialog
}
