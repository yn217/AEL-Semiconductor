// Load registered, Core-validated SVG only when the reader expands it.
// A shadow root keeps SVG IDs and references local to this preview.
export function setupDiagramPreviews(request,getSnapshot){
  const pending=new WeakMap()
  document.addEventListener('toggle',event=>{
    const details=event.target
    if(!(details instanceof HTMLDetailsElement)||!details.dataset.diagramPreview)return
    const canvas=details.querySelector('[data-diagram-canvas]')
    const status=message=>{if(canvas.shadowRoot)canvas.shadowRoot.replaceChildren(document.createTextNode(message));else canvas.textContent=message}
    pending.get(details)?.abort();pending.delete(details)
    if(!details.open){status('');return}
    const controller=new AbortController(), snapshot=getSnapshot()
    pending.set(details,controller);status('図を取得中…')
    request('/api/v1/diagram/'+snapshot.snapshotId+'/'+details.dataset.diagramPreview,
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
      }).catch(error=>{if(!controller.signal.aborted)status(error.message)})
  },true)
}
