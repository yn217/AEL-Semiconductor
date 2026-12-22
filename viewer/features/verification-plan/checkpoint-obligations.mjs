import {fieldPage} from '../../services/field-pages.mjs'

// Resolve only the explicitly referenced obligations for this checkpoint.
export function openCheckpointObligations(checkpoint,{request,snapshot,openRequirement}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','チェックポイントの検証義務')
  dialog.innerHTML='<header><strong>検証義務</strong><button data-close>閉じる</button></header>'+
    '<p data-context></p><label>義務 <select data-select></select></label>'+
    '<nav><button data-prev>前へ</button><span data-count></span><button data-next>次へ</button></nav>'+
    '<section data-detail role="status"></section>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s), refs=checkpoint.obligationRefs||[]
  let offset=0, controller=null
  $('[data-context]').textContent=checkpoint.id+' · '+checkpoint.expected
  async function select(id){
    controller?.abort();controller=new AbortController()
    const active=controller, detail=$('[data-detail]')
    detail.textContent='検証義務を取得中…'
    try{
      const query=new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId})
      const response=await request('/api/v1/entities/'+encodeURIComponent(id)+'?'+query,{
        signal:active.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const result=await response.json()
      if(active.signal.aborted)return
      if(!response.ok||result.snapshotId!==snapshot.snapshotId||result.profileId!==snapshot.profileId)
        throw Error(result.message||'版が変わりました。再読み込みしてください。')
      const ob=result.data
      if(ob?.id!==id||ob.kind!=='VerificationObligation')throw Error('検証義務の参照が無効です。')
      const title=document.createElement('strong'), body=document.createElement('p')
      title.textContent=ob.id+' · '+ob.title
      body.textContent=[ob.requirementId+' / '+ob.acceptanceId,ob.viewpoint,ob.profileId,
        ob.applicability,ob.condition,ob.reason].filter(Boolean).join(' · ')
      detail.replaceChildren(title,body)
      const link=document.createElement('button');link.textContent='要求 '+ob.requirementId+' を開く'
      link.onclick=async()=>{
        try{await openRequirement(ob.requirementId);dialog.close()}
        catch(error){body.textContent=error.message}
      }
      detail.append(link)
    }catch(error){if(!active.signal.aborted)detail.textContent=error.message}
  }
  function show(){
    const page=fieldPage(refs,offset)
    offset=page.start
    const picker=$('[data-select]');picker.replaceChildren()
    for(const id of page.items)picker.add(new Option(id,id))
    $('[data-count]').textContent=page.total?(offset+1)+'–'+(offset+page.items.length)+' / '+page.total:'参照なし'
    $('[data-prev]').disabled=page.previous===null;$('[data-next]').disabled=page.next===null
    if(page.items.length)select(page.items[0])
    else $('[data-detail]').textContent='検証義務は未関連です。'
  }
  $('[data-select]').onchange=e=>select(e.target.value)
  $('[data-prev]').onclick=()=>{offset=Math.max(0,offset-20);show()}
  $('[data-next]').onclick=()=>{offset+=20;show()}
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{controller?.abort();dialog.remove()}
  dialog.showModal();show()
}
