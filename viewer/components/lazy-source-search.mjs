import {createLazyFeature} from '../services/lazy-action.mjs'
import {rightSearchPane,sourceSearchShortcut} from '../features/spec-rtl/source-search-target.mjs'

// Preserve keyboard and button entry points while deferring the search UI and
// its dependencies until a search is requested.
export function createLazySourceSearch(getFile,getFiles,worker,getArtifact){
  let view=null,session='',snapshot='',pane='spec',intent=0
  const ensure=createLazyFeature(async()=>{
    const {setupSourceSearch}=await import('../features/spec-rtl/source-search.js')
    document.removeEventListener('keydown',onKey,true)
    document.removeEventListener('click',onClick,true)
    document.removeEventListener('pointerdown',remember,true)
    document.removeEventListener('focusin',remember,true)
    view=setupSourceSearch(getFile,getFiles,worker,getArtifact)
    view.setSession(session,snapshot)
    view.setPane(pane)
  })
  function request(action){
    const ticket=++intent
    ensure().then(()=>{if(ticket===intent)action(view)}).catch(error=>{
      const notice=document.getElementById('notice')
      if(notice)notice.textContent='原文検索を読み込めませんでした。再試行できます。'
      console.error(error)
    })
  }
  function remember(event){
    const target=event.target.closest?.('#spec,#rtl,#verification')?.id
    if(target&&getFile(target))pane=target
  }
  function onKey(event){
    const shortcut=sourceSearchShortcut(event)
    if(!shortcut||event.target.closest?.('dialog[open]')||document.querySelector('dialog:modal'))return
    if(shortcut==='global'){
      event.preventDefault();event.stopImmediatePropagation()
      request(search=>search.openGlobal());return
    }
    const target=event.target.closest?.('#spec,#rtl,#verification')?.id||pane
    if(getFile(target)){
      event.preventDefault();event.stopImmediatePropagation()
      request(search=>search.open(target))
    }
  }
  function onClick(event){
    const button=event.target.closest?.('[data-search-pane]')
    if(!button||button.disabled)return
    event.preventDefault();event.stopImmediatePropagation()
    const kind=document.getElementById('right-kind').value
    const target=button.dataset.searchPane==='right'?rightSearchPane(kind):'spec'
    if(target)request(search=>search.open(target))
  }
  for(const [id,label] of [['spec','比較元の原文'],['rtl','比較コードの原文'],['verification','検証原文']]){
    const region=document.getElementById(id)
    region.tabIndex=0
    if(!region.hasAttribute('role'))region.setAttribute('role','region')
    region.setAttribute('aria-label',label)
  }
  document.addEventListener('keydown',onKey,true)
  document.addEventListener('click',onClick,true)
  document.addEventListener('pointerdown',remember,true)
  document.addEventListener('focusin',remember,true)
  return {
    setSession(nextSession,nextSnapshot){session=nextSession;snapshot=nextSnapshot;view?.setSession(session,snapshot)},
    open(target,term){request(search=>search.open(target,term))},
    openGlobal(){request(search=>search.openGlobal())},
    openTrace(id){request(search=>search.openTrace(id))}
  }
}
