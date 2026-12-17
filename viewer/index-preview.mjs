export function openIndexPreview(){
  if(document.querySelector('#index-preview-dialog'))return
  const dialog=document.createElement('dialog')
  dialog.id='index-preview-dialog'
  dialog.innerHTML=`<header><strong>索引前の原文</strong><button data-close>閉じる</button></header>
    <p>読取専用です。要求・リンクは索引完了後に表示できます。</p>
    <label>種類 <select data-kind><option value="spec">仕様</option><option value="rtl">RTL</option></select></label>
    <label>原文 <select data-files></select></label>
    <form data-path-form><label>プロジェクト相対パス <input data-path required></label>
      <button>開く</button></form>
    <pre data-text></pre><nav><button data-prev>前へ</button><button data-next>次へ</button></nav>
    <p role="status" data-status></p>`
  document.body.append(dialog)
  const find=s=>dialog.querySelector(s), files=find('[data-files]')
  let controller, catalogController, kind='spec', offsets=[0], page=0, next=null, selectedPath='', version=null, listTruncated=false
  const lifetime=new AbortController()
  async function load(){
    controller?.abort()
    controller=new AbortController()
    const signal=controller.signal
    next=null
    find('[data-next]').disabled=true
    find('[data-prev]').disabled=page===0
    if(!selectedPath)return
    find('[data-status]').textContent='原文を取得中…'
    try{
      const query=new URLSearchParams({path:selectedPath,offset:String(offsets[page])})
      if(version)query.set('version',version)
      const response=await fetch('/api/preview/'+kind+'?'+query,{signal})
      if(response.status===409)throw Error('原文が変更されました。開き直してください。')
      if(!response.ok)throw Error('原文を読み込めません。')
      const data=await response.json()
      if(signal.aborted)return
      find('[data-text]').textContent=data.text
      find('[data-text]').scrollTop=0
      next=data.next
      version=data.version
      find('[data-next]').disabled=next===null
      find('[data-status]').textContent='読取位置 '+data.offset+' byte'+
        (listTruncated?' · 一覧は先頭200件までです。相対パスで追加指定できます。':'')
    }catch(error){if(!signal.aborted)find('[data-status]').textContent=error.message}
  }
  function select(path){
    selectedPath=path
    version=null
    find('[data-text]').textContent=''
    find('[data-path]').value=path
    offsets=[0];page=0;load()
  }
  files.onchange=()=>select(files.value)
  find('[data-path-form]').onsubmit=event=>{
    event.preventDefault()
    select(find('[data-path]').value.trim())
  }
  find('[data-prev]').onclick=()=>{if(page>0){page--;load()}}
  find('[data-next]').onclick=()=>{if(next!==null){offsets[++page]=next;load()}}
  find('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{lifetime.abort();controller?.abort();catalogController?.abort();dialog.remove()}
  dialog.showModal()
  function catalog(){
    catalogController?.abort();controller?.abort()
    catalogController=new AbortController()
    const signal=catalogController.signal
    kind=find('[data-kind]').value
    files.replaceChildren();selectedPath='';version=null;next=null;listTruncated=false
    find('[data-path]').value='';find('[data-text]').textContent=''
    find('[data-prev]').disabled=true;find('[data-next]').disabled=true
    find('[data-status]').textContent='一覧を取得中…'
    fetch('/api/preview/'+(kind==='spec'?'specs':'rtls'),{signal}).then(async response=>{
    if(!response.ok)throw Error('原文一覧を取得できません。')
    const data=await response.json()
    if(signal.aborted)return
    for(const path of data.items)files.add(new Option(path,path))
    listTruncated=data.truncated
    // A manually entered path takes precedence over a late catalog response.
    if(!selectedPath&&!find('[data-path]').value.trim()){
      if(!data.items.length)find('[data-status]').textContent='原文がありません。'
      else select(files.value)
    }
    }).catch(error=>{if(!signal.aborted)find('[data-status]').textContent=error.message})
  }
  find('[data-kind]').onchange=catalog
  catalog()
}
