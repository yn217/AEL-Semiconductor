export function openIndexPreview(){
  if(document.querySelector('#index-preview-dialog'))return
  const dialog=document.createElement('dialog')
  dialog.id='index-preview-dialog'
  dialog.innerHTML=`<header><strong>索引前の原文比較</strong><div><button data-open-indexed disabled>選択ファイルを通常ビューで開く</button> <button data-close>閉じる</button></div></header>
    <p data-index-status role="status">読取専用です。要求・リンクは索引完了後に表示できます。</p>
    <div class="index-preview-panes"></div>`
  document.body.append(dialog)
  const lifetime=new AbortController(), cleanups=[], selected={spec:null,rtl:null}
  const openIndexed=dialog.querySelector('[data-open-indexed]')
  let ready=document.documentElement.dataset.indexReady==='true'
  function updateButton(){openIndexed.disabled=!ready||!selected.spec||!selected.rtl}
  function indexReady(){
    ready=true;updateButton()
    dialog.querySelector('[data-index-status]').textContent=
      '索引が完了しました。選択ファイルを通常ビューで開けます。'
  }
  window.addEventListener('sael:index-ready',indexReady,{signal:lifetime.signal})
  if(ready)indexReady()
  openIndexed.onclick=async()=>{
    openIndexed.disabled=true
    const detail={...selected,opened:false}
    try{
      window.dispatchEvent(new CustomEvent('sael:open-source-pair',{detail}))
      await detail.complete
      if(detail.opened)dialog.close()
      else dialog.querySelector('[data-index-status]').textContent=detail.error||'通常ビューを開けません。'
    }catch(error){dialog.querySelector('[data-index-status]').textContent=error.message}
    finally{updateButton()}
  }
  function pane(kind,title){
    const section=document.createElement('section')
    section.innerHTML=`<h3></h3><label>原文 <select data-files></select></label>
      <form><label>プロジェクト相対パス <input data-path required></label><button>開く</button></form>
      <pre data-text tabindex="0"></pre><nav><button data-prev>前へ</button><button data-next>次へ</button></nav>
      <p role="status" data-status></p>`
    section.querySelector('h3').textContent=title
    dialog.querySelector('.index-preview-panes').append(section)
    const find=s=>section.querySelector(s), files=find('[data-files]')
    let controller, offsets=[0], page=0, next=null, selectedPath='', version=null, truncated=false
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
        selected[kind]={path:selectedPath,offset:data.offset,version:data.version};updateButton()
        find('[data-text]').scrollTop=0
        next=data.next
        version=data.version
        find('[data-next]').disabled=next===null
        find('[data-status]').textContent='読取位置 '+data.offset+' byte'+
          (truncated?' · 一覧は先頭200件までです。相対パスで追加指定できます。':'')
      }catch(error){if(!signal.aborted)find('[data-status]').textContent=error.message}
    }
    function select(path){
      selected[kind]=null;updateButton()
      selectedPath=path;version=null
      find('[data-text]').textContent=''
      find('[data-path]').value=path
      offsets=[0];page=0;load()
    }
    files.onchange=()=>select(files.value)
    find('form').onsubmit=event=>{event.preventDefault();select(find('[data-path]').value.trim())}
    find('[data-prev]').onclick=()=>{if(page>0){page--;load()}}
    find('[data-next]').onclick=()=>{if(next!==null){offsets[++page]=next;load()}}
    cleanups.push(()=>controller?.abort())
    fetch('/api/preview/'+(kind==='spec'?'specs':'rtls'),{signal:lifetime.signal}).then(async response=>{
      if(!response.ok)throw Error('原文一覧を取得できません。')
      const data=await response.json()
      if(lifetime.signal.aborted)return
      for(const path of data.items)files.add(new Option(path,path))
      truncated=data.truncated
      if(!selectedPath&&!find('[data-path]').value.trim()){
        if(!data.items.length)find('[data-status]').textContent='原文がありません。'
        else select(files.value)
      }
    }).catch(error=>{if(!lifetime.signal.aborted)find('[data-status]').textContent=error.message})
  }
  pane('spec','仕様')
  pane('rtl','RTL')
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{lifetime.abort();for(const cleanup of cleanups)cleanup();dialog.remove()}
  dialog.showModal()
}
