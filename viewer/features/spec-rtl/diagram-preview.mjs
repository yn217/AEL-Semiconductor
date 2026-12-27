// Load registered, Core-validated SVG only when the reader expands it.
// A shadow root keeps SVG IDs and references local to this preview.
export function setupDiagramPreviews(request,getSnapshot){
  const pending=new WeakMap(), loaded=new WeakMap(), closed=new Map()
  const maxClosedChars=8*1024*1024
  let closedChars=0
  function forgetClosed(details){
    const size=closed.get(details)
    if(size!==undefined){closedChars-=size;closed.delete(details)}
  }
  function cacheClosed(details){
    forgetClosed(details)
    const entry=loaded.get(details)
    if(!entry)return false
    if(entry.size>maxClosedChars){loaded.delete(details);return false}
    closed.set(details,entry.size);closedChars+=entry.size
    while(closed.size>4||closedChars>maxClosedChars){
      const oldest=closed.keys().next().value
      forgetClosed(oldest)
      const old=loaded.get(oldest)
      old?.shadow.replaceChildren()
      loaded.delete(oldest)
    }
    return true
  }
  document.addEventListener('toggle',event=>{
    const details=event.target
    if(!(details instanceof HTMLDetailsElement)||!details.dataset.diagramPreview)return
    const canvas=details.querySelector('[data-diagram-canvas]')
    const status=message=>{if(canvas.shadowRoot)canvas.shadowRoot.replaceChildren(document.createTextNode(message));else canvas.textContent=message}
    pending.get(details)?.abort();pending.delete(details)
    // A collapsed details element retains its shadow tree. Keep the validated
    // SVG mounted so reopening does not fetch and parse the whole diagram.
    if(!details.open){if(!cacheClosed(details))status('');return}
    forgetClosed(details)
    const snapshot=getSnapshot(), id=details.dataset.diagramPreview, prior=loaded.get(details)
    if(prior&&prior.snapshot===snapshot.snapshotId&&prior.session===snapshot.session&&
      prior.id===id&&prior.canvas===canvas&&canvas.shadowRoot===prior.shadow&&prior.shadow.firstElementChild)return
    loaded.delete(details)
    const controller=new AbortController()
    pending.set(details,controller);status('図を取得中…')
    request('/api/v1/diagram/'+snapshot.snapshotId+'/'+id,
      {signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      .then(response=>{if(!response.ok)throw Error('図を取得できません。');return response.json()})
      .then(data=>{
        if(controller.signal.aborted||!details.isConnected||!details.open)return
        const parsed=new DOMParser().parseFromString(data.svg,'image/svg+xml'), root=parsed.documentElement
        if(root.localName!=='svg'||root.namespaceURI!=='http://www.w3.org/2000/svg'||parsed.querySelector('parsererror'))
          throw Error('SVGを解析できません。')
        const svg=document.importNode(root,true)
        svg.setAttribute('width','100%');svg.setAttribute('height','240')
        svg.setAttribute('preserveAspectRatio','xMidYMid meet')
        canvas.textContent=''
        const shadow=canvas.shadowRoot||canvas.attachShadow({mode:'open'})
        shadow.replaceChildren(svg)
        if(data.stale)shadow.append(document.createTextNode('図の関連付けは旧版です。'))
        loaded.set(details,{snapshot:snapshot.snapshotId,session:snapshot.session,id,canvas,shadow,size:data.svg.length})
      }).catch(error=>{if(!controller.signal.aborted)status(error.message)})
  },true)
}
