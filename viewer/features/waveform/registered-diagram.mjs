import {mountDiagramWaveCandidates} from './diagram-wave-candidates.mjs'
// Read-only registered diagram. Selection uses registered SVG element IDs only.
export function mountRegisteredDiagram(host,{request,context,openSource,openWaveSignal}){
  const doc=host.ownerDocument, ns='http://www.w3.org/2000/svg'
  const el=(tag,text)=>{const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;return n}
  const input=el('input'), load=el('button','登録図を表示'), status=el('p'), surface=el('div')
  input.placeholder='登録図 ID';input.setAttribute('aria-label','登録図 ID')
  load.type='button';status.setAttribute('role','status')
  const plus=el('button','拡大'),minus=el('button','縮小'),reset=el('button','全体表示'),links=el('section')
  const trace=el('button','追跡経路を原文アンカーで重ねる')
  for(const b of [plus,minus,reset,trace])b.type='button'
  surface.style.cssText='overflow:hidden;min-height:160px;height:300px;background:#17212b;position:relative'
  host.append(el('h3','登録済み回路図'),input,load,plus,minus,reset,trace,status,surface,links)
  let controller,linkController,traceController,serial=0,svg,box,original,overlay,known=new Set(),nodes=new Map(),pin,path,traceLayer,waveCandidates=null,panFrame=null
  const valid=()=>pin&&context().snapshotId===pin.snapshotId&&context().profileId===pin.profileId
  async function json(url,signal,ctx){
    const r=await request(url,{signal,headers:{'X-SAEL-Session':ctx.session||''}})
    if(!r.ok)throw Error('登録図を取得できません。')
    return r.json()
  }
  function setBox(){
    if(svg&&box)svg.setAttribute('viewBox',box.join(' '))
  }
  function schedulePan(){
    if(panFrame!==null)return
    panFrame=requestAnimationFrame(()=>{panFrame=null;setBox()})
  }
  function finishPan(){
    if(panFrame===null)return
    cancelAnimationFrame(panFrame);panFrame=null;setBox()
  }
  function zoom(factor){
    if(!valid()||!box)return
    const w=Math.max(original[2]/32,Math.min(original[2]*4,box[2]*factor))
    const h=w*original[3]/original[2]
    box=[box[0]+(box[2]-w)/2,box[1]+(box[3]-h)/2,w,h];setBox()
  }
  plus.onclick=()=>zoom(.75);minus.onclick=()=>zoom(1/.75)
  reset.onclick=()=>{if(original&&valid()){box=[...original];setBox()}}
  function clearTrace(){traceController?.abort();traceLayer?.remove();traceLayer=null}
  async function highlightTrace(items,signal,selectedPath){
    traceLayer?.remove();traceLayer=null
    if(signal.aborted||!valid()||!svg||!path)return
    const spans=[]
    for(const edge of path.edges||[])for(const s of edge.sourceSpans||[])
      if(Number.isSafeInteger(s.start)&&Number.isSafeInteger(s.end)&&s.start<s.end)spans.push(s)
    const byArtifact=new Map()
    for(const s of spans){
      if(!byArtifact.has(s.artifactId))byArtifact.set(s.artifactId,[])
      byArtifact.get(s.artifactId).push(s)
    }
    for(const [artifact,ranges] of byArtifact){
      ranges.sort((a,b)=>a.start-b.start||a.end-b.end)
      const merged=[]
      for(const r of ranges){
        const last=merged.at(-1)
        if(last&&r.start<=last.end)last.end=Math.max(last.end,r.end)
        else merged.push({start:r.start,end:r.end})
      }
      byArtifact.set(artifact,merged)
    }
    function overlaps(a){
      const ranges=byArtifact.get(a.artifactId)||[]
      let lo=0,hi=ranges.length
      while(lo<hi){const mid=(lo+hi)>>>1;if(ranges[mid].end<=a.start)lo=mid+1;else hi=mid}
      return lo<ranges.length&&ranges[lo].start<a.end
    }
    const layer=doc.createElementNS(ns,'g')
    layer.setAttribute('pointer-events','none')
    let base=svg.getScreenCTM()
    let count=0,matched=0
    for(let i=0;i<items.length;i++){
      if(i&&i%250===0){
        await new Promise(resolve=>requestAnimationFrame(resolve))
        if(signal.aborted||!valid()||path!==selectedPath)return
        base=svg.getScreenCTM()
      }
      const item=items[i]
      if(!item.ranges.some(overlaps))continue
      matched++
      if(count>=500)continue
      const node=nodes.get(item.elementId),matrix=node?.getScreenCTM()
      if(!node?.getBBox||!base||!matrix)continue
      const b=node.getBBox(),m=base.inverse().multiply(matrix),r=doc.createElementNS(ns,'rect')
      for(const [k,v] of Object.entries({x:b.x,y:b.y,width:b.width,height:b.height,
        transform:`matrix(${m.a} ${m.b} ${m.c} ${m.d} ${m.e} ${m.f})`,
        fill:'#ffb52e33',stroke:'#ffb52e','stroke-width':2,'vector-effect':'non-scaling-stroke'}))r.setAttribute(k,v)
      layer.append(r);count++
    }
    svg.append(layer);traceLayer=layer
    status.textContent='原文アンカーが重なる候補 '+matched+' 要素（描画 '+count+'）。信号の同一性は未確定です。'
  }
  trace.onclick=async()=>{
    if(!valid()||!path||path.snapshotId!==pin.snapshotId||path.profileId!==pin.profileId){
      status.textContent='現行版の図と追跡経路を取得してください。';return
    }
    clearTrace()
    const owner=traceController=new AbortController(),ctx=pin,selectedPath=path
    try{
      const data=await json('/api/v1/diagram/'+ctx.snapshotId+'/'+ctx.id+'?anchors=all',owner.signal,ctx)
      if(owner.signal.aborted||!valid()||path!==selectedPath)return
      await highlightTrace(data.items||[],owner.signal,selectedPath)
    }catch(e){if(!owner.signal.aborted)status.textContent=e.message}
  }
  function clearWaveCandidates(){waveCandidates?.dispose();waveCandidates=null}
  async function select(id){
    if(!valid()||!known.has(id))return
    linkController?.abort();const owner=linkController=new AbortController(),ctx=pin
    clearWaveCandidates();overlay?.remove();links.replaceChildren()
    const node=nodes.get(id)
    try{
      const rect=node?.getBBox(), base=svg.getScreenCTM(), matrix=node?.getScreenCTM()
      if(rect&&base&&matrix){
        const m=base.inverse().multiply(matrix)
        overlay=doc.createElementNS(ns,'rect')
        for(const [k,v] of Object.entries({x:rect.x,y:rect.y,width:rect.width,height:rect.height,
          transform:`matrix(${m.a} ${m.b} ${m.c} ${m.d} ${m.e} ${m.f})`,
          fill:'#28b7ff33',stroke:'#28b7ff','stroke-width':2,'vector-effect':'non-scaling-stroke',
          'pointer-events':'none'}))overlay.setAttribute(k,v)
        svg.append(overlay)
      }
      status.textContent='選択要素 '+id
      const data=await json('/api/v1/diagram/'+ctx.snapshotId+'/'+ctx.id+'?element='+encodeURIComponent(id),owner.signal,ctx)
      if(owner.signal.aborted||!valid())return
      for(const item of data.items||[]){
        links.append(el('p','要求: '+(item.requirementIds||[]).join(', ')))
        for(const anchor of item.anchors||[]){
          const b=el('button',anchor.artifactId+' L'+anchor.span.startLine)
          b.type='button';b.onclick=async()=>{try{await openSource(anchor)}catch(e){status.textContent=e.message}}
          links.append(b)
        }
        if(item.unresolvedAnchorIds?.length)links.append(el('p','未解決アンカー: '+item.unresolvedAnchorIds.join(', ')))
      }
      if(!links.childNodes.length)links.append(el('p','登録された根拠はありません。'))
      const anchors=(data.items||[]).flatMap(item=>item.anchors||[])
      const snapshot=context(), files=(snapshot.records||[]).filter(r=>r.kind==='Artifact')
      if(openWaveSignal&&anchors.some(a=>files.some(f=>f.id===a.artifactId&&f.artifactKind==='rtl'))){
        waveCandidates=mountDiagramWaveCandidates(links,{request,snapshot,files,anchors,
          openSignal:args=>openWaveSignal({...args,returnToDiagram:()=>valid()&&linkController===owner})})
      }

    }catch(e){if(!owner.signal.aborted)status.textContent=e.message}
  }
  load.onclick=async()=>{
    controller?.abort();linkController?.abort();clearWaveCandidates();clearTrace()
    const owner=controller=new AbortController(),seq=++serial,ctx=context(),id=input.value.trim()
    if(!/^[A-Z][A-Z0-9_-]*$/.test(id)){status.textContent='登録図 ID を確認してください。';return}
    status.textContent='取得中…'
    try{
      const data=await json('/api/v1/diagram/'+ctx.snapshotId+'/'+id,owner.signal,ctx)
      if(owner.signal.aborted||seq!==serial||context().snapshotId!==ctx.snapshotId||context().profileId!==ctx.profileId)return
      if(data.stale||data.snapshotId!==ctx.snapshotId||data.profileId!==ctx.profileId)throw Error('図の版が一致しません。')
      const parsed=new DOMParser().parseFromString(data.svg,'image/svg+xml'),root=parsed.documentElement
      if(root.localName!=='svg'||root.namespaceURI!==ns||parsed.querySelector('parsererror'))throw Error('図を解析できません。')
      const bounds=root.getAttribute('viewBox')?.trim().split(/[ ,]+/).map(Number)
      if(bounds?.length!==4||!bounds.every(Number.isFinite)||bounds[2]<=0||bounds[3]<=0)throw Error('図の範囲が不正です。')
      svg=doc.importNode(root,true);original=bounds;box=[...bounds];known=new Set(data.mapped||[])
      nodes=new Map([...svg.querySelectorAll('[id]')].filter(n=>known.has(n.id)).map(n=>[n.id,n]))
      pin={snapshotId:ctx.snapshotId,profileId:ctx.profileId,id}
      svg.setAttribute('width','100%');svg.setAttribute('height','100%')
      let drag=null, moved=false
      svg.onpointerdown=e=>{
        if(e.button!==0)return
        const inverse=svg.getScreenCTM()?.inverse()
        if(!inverse)return
        drag={x:e.clientX,y:e.clientY,box:[...box],inverse,id:e.pointerId};moved=false
      }
      svg.onpointermove=e=>{
        if(!drag||drag.id!==e.pointerId)return
        const dx=e.clientX-drag.x,dy=e.clientY-drag.y
        if(!moved&&Math.hypot(dx,dy)<4)return
        if(!moved){moved=true;svg.setPointerCapture(e.pointerId)}
        const m=drag.inverse
        box=[drag.box[0]-m.a*dx-m.c*dy,drag.box[1]-m.b*dx-m.d*dy,drag.box[2],drag.box[3]]
        schedulePan()
      }
      svg.onpointerup=svg.onpointercancel=()=>{drag=null;finishPan()}
      svg.onpointerleave=()=>{if(!moved)drag=null}
      svg.onclick=e=>{
        if(moved){moved=false;return}
        let node=e.target
        while(node&&node!==svg){if(known.has(node.id)){void select(node.id);return}node=node.parentElement}
      }
      surface.replaceChildren(svg);links.replaceChildren()
      status.textContent='登録要素を選択すると根拠を表示します。'
    }catch(e){if(!owner.signal.aborted)status.textContent=e.message}
  }
  return {setPath(value){if(path!==value){path=value;clearTrace()}},dispose(){
    controller?.abort();linkController?.abort();clearWaveCandidates();finishPan();clearTrace();pin=null;surface.replaceChildren();links.replaceChildren()
  }}
}
