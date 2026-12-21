// Browse the artifacts referenced by one requirement without loading all anchors.
export function setupSpecFiles({button,endpoint,locationsEndpoint,getOwner,choose,request=fetch}){
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','関連仕様ファイル')
  dialog.innerHTML=`<header><strong>関連仕様ファイル</strong><button data-close>閉じる</button></header>
    <form><label>パス・ID <input type="search" maxlength="128"></label><button>検索</button></form>
    <p role="status"></p><button data-back hidden>ファイル一覧へ</button><div data-results></div>
    <nav><button data-prev>前へ</button><button data-next>次へ</button></nav>`
  document.body.append(dialog)
  const part=selector=>dialog.querySelector(selector)
  let controller=null,owner=null,start=0,query='',selectedFile=null,fileOffset=0
  const stop=()=>{controller?.abort();controller=null}
  async function load(offset=0){
    stop();controller=new AbortController()
    const signal=controller.signal
    start=offset;fileOffset=offset;selectedFile=null
    part('[data-back]').hidden=true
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
        const ranges=document.createElement('button')
        ranges.textContent='範囲一覧'
        ranges.onclick=()=>loadLocations(file)
        row.append(link,ranges);part('[data-results]').append(row)
      }
      part('[data-prev]').disabled=start===0
      part('[data-next]').disabled=start+50>=page.total
    }catch(error){if(!signal.aborted)part('[role=status]').textContent=error.message}
  }
  async function loadLocations(file,offset=0){
    stop();controller=new AbortController()
    const signal=controller.signal
    selectedFile=file;start=offset
    part('[data-back]').hidden=false
    part('[data-results]').replaceChildren()
    part('[data-prev]').disabled=part('[data-next]').disabled=true
    part('[role=status]').textContent='範囲を取得中…'
    try{
      const params=new URLSearchParams({artifact:file.id,start:String(offset)})
      const response=await request(locationsEndpoint+owner+'?'+params,{signal})
      if(!response.ok)throw Error('仕様範囲を取得できません。')
      const page=await response.json()
      if(signal.aborted||!dialog.open)return
      part('[role=status]').textContent=file.path+' · '+(page.total?offset+1:0)+'–'+
        (offset+page.items.length)+' / '+page.total
      for(const anchor of page.items){
        const span=anchor.snapshot.span, row=document.createElement('p'), link=document.createElement('button')
        link.textContent=anchor.id+' · L'+span.startLine+':'+span.startColumn+'–'+span.endLine+':'+span.endColumn
        link.onclick=()=>{if(getOwner()===owner){dialog.close();choose(owner,file,anchor)}}
        row.append(link);part('[data-results]').append(row)
      }
      part('[data-prev]').disabled=offset===0
      part('[data-next]').disabled=offset+50>=page.total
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
  part('[data-back]').onclick=()=>load(fileOffset)
  part('[data-prev]').onclick=()=>selectedFile?loadLocations(selectedFile,Math.max(0,start-50)):load(Math.max(0,start-50))
  part('[data-next]').onclick=()=>selectedFile?loadLocations(selectedFile,start+50):load(start+50)
  return dialog
}
