import {createDiagramPaint,revealDiagramBounds,createDiagramBoundsCache,createDiagramSpatialIndex} from '../../rendering/diagram-paint.mjs'
import {request} from '../../services/connection.mjs'
import {mountDiagramWaveCandidates} from '../waveform/diagram-wave-candidates.mjs'

export function setupDiagram(files,snapshot,{requirement,chooseRequirement,openWaveSignal},trigger=null){
  const diagrams=files.filter(f=>f.artifactKind==='diagram'&&/\.svg$/i.test(f.path))
  const button=trigger||document.createElement('button');button.textContent='回路図'
  if(!trigger)document.getElementById('evidence-commands').append(button)
  const panel=document.createElement('dialog')
  panel.className='diagram-panel';panel.setAttribute('aria-label','回路図ビュー')
  panel.innerHTML='<header><strong>回路図</strong><span data-info></span><button data-close>閉じる</button></header>'+
    '<div class="diagram-tools"><select data-file aria-label="回路図"></select>'+
    '<button data-fit>全体</button><button data-in>拡大</button><button data-out>縮小</button>'+
    '<button data-highlight>選択仕様を強調</button></div>'+
    '<div class="diagram-layout"><div data-canvas tabindex="0" aria-label="回路図表示"></div>'+
    '<aside data-details role="status"></aside></div>'
  document.body.append(panel)
  const $=name=>panel.querySelector('[data-'+name+']')
  const headers={'X-SAEL-Session':snapshot.session||''}
  const file=$('file'), canvas=$('canvas'), details=$('details')
  const node=(tag,text)=>{const e=document.createElement(tag);e.textContent=text;return e}
  for(const f of diagrams){const opt=node('option',f.path);opt.value=f.id;file.append(opt)}
  let svg=null, original=null, box=null, mapped=new Set(), byId=new Map(), ticket=0, waveCandidates=null
  const boundsCache=createDiagramBoundsCache()
  let paintFrame=0
  function clearWaveCandidates(){waveCandidates?.dispose();waveCandidates=null}
  let paint=createDiagramPaint(byId)
  const viewportPanel=document.createElement('details'),viewportTitle=document.createElement('summary')
  const viewportList=document.createElement('div'),viewportStatus=document.createElement('p')
  viewportTitle.textContent='表示範囲の回路要素'
  viewportList.style.cssText='max-height:160px;overflow:auto;display:flex;flex-wrap:wrap;gap:4px'
  viewportPanel.append(viewportTitle,viewportStatus,viewportList);panel.append(viewportPanel)
  let spatial=null,spatialOwner=null,viewportTimer=0,lastViewportKey=''
  function refreshViewport(){
    if(!viewportPanel.open||!spatial||!box)return
    const result=spatial.query(box,100)
    const key=JSON.stringify([spatial.size,result.more,result.items.map(i=>i.id)])
    if(key===lastViewportKey)return
    lastViewportKey=key
    viewportList.replaceChildren()
    viewportStatus.textContent='索引済み '+spatial.size+' 要素 · 表示 '+result.items.length+
      (result.more?'+':'')+' 件'
    for(const item of result.items){
      const button=node('button',item.id)
      button.onclick=()=>{reveal([item.id]);void selectElement(item.id)}
      viewportList.append(button)
    }
  }
  viewportPanel.ontoggle=()=>{
    if(!viewportPanel.open){spatialOwner=null;spatial=null;lastViewportKey='';return}
    if(svg&&original&&!spatial)indexDiagram(svg,mapped,original)
    else refreshViewport()
  }
  function scheduleViewport(){
    if(!viewportPanel.open||viewportTimer)return
    viewportTimer=setTimeout(()=>{viewportTimer=0;refreshViewport()},100)
  }
  function indexDiagram(owner,ids,bounds){
    const index=createDiagramSpatialIndex(bounds)
    spatialOwner=owner;spatial=index
    const iterator=ids[Symbol.iterator]()
    function slice(){
      if(spatialOwner!==owner||!panel.open||svg!==owner)return
      const deadline=performance.now()+5
      let done=false
      while(performance.now()<deadline){
        const step=iterator.next()
        if(step.done){done=true;break}
        const b=measureBounds(step.value)
        if(b)index.add(step.value,b)
      }
      if(viewportPanel.open)viewportStatus.textContent='回路要素を索引中… '+index.size
      if(done){refreshViewport();return}
      requestAnimationFrame(slice)
    }
    requestAnimationFrame(slice)
  }
  function measureBounds(id){
    if(!svg)return null
    const el=byId.get(id),root=svg.getCTM()?.inverse()
    if(!el?.getBBox||!root)return null
    try{return boundsCache.get(id,()=>{
      const matrix=el.getCTM()
      if(!matrix)return null
      const b=el.getBBox(),transform=root.multiply(matrix)
      const points=[[b.x,b.y],[b.x+b.width,b.y],[b.x,b.y+b.height],
        [b.x+b.width,b.y+b.height]].map(([x,y])=>new DOMPoint(x,y).matrixTransform(transform))
      return [Math.min(...points.map(p=>p.x)),Math.min(...points.map(p=>p.y)),
        Math.max(...points.map(p=>p.x)),Math.max(...points.map(p=>p.y))]
    })}catch{return null}
  }
  const url=params=>'/api/v1/diagram/'+snapshot.snapshotId+'/'+file.value+
    (params?'?'+new URLSearchParams(params):'')
  async function get(params){
    const response=await fetch(url(params),{headers})
    if(!response.ok)throw Error('回路図を取得できません。SVG形式と対応要素を確認してください。')
    return response.json()
  }
  function applyBox(){
    if(paintFrame)return
    paintFrame=requestAnimationFrame(()=>{
      paintFrame=0
      if(svg&&box)svg.setAttribute('viewBox',box.join(' '))
      scheduleViewport()
    })
  }
  function zoom(factor,point){
    if(!box)return
    const [x,y,w,h]=box, p=point||[x+w/2,y+h/2]
    const nw=w*factor,nh=h*factor
    if(nw<original[2]/100||nw>original[2]*10)return
    box=[p[0]+(x-p[0])*factor,p[1]+(y-p[1])*factor,nw,nh];applyBox()
  }
  function point(e){
    const matrix=svg?.getScreenCTM()
    if(!matrix)return null
    const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix.inverse())
    return [p.x,p.y]
  }
  function highlight(ids){paint.highlight(ids)}
  function reveal(ids){
    if(!svg||!box)return
    const root=svg.getCTM()?.inverse()
    if(!root)return
    let fallback=null, inspected=0
    for(const id of ids){
      // Bound geometry reads on dense diagrams. Reveal the first linked
      // element if none of the nearby candidates is already visible.
      if(inspected++>=32)break
      const el=byId.get(id)
      if(!el?.getBBox)continue
      try{
        const bounds=measureBounds(id)
        if(!bounds)continue
        const next=revealDiagramBounds(box,bounds)
        if(next[0]===box[0]&&next[1]===box[1])return
        fallback??=next
      }catch{}
    }
    if(fallback){box=fallback;applyBox()}
  }
  async function highlightRequirement(){
    const id=requirement()
    if(!svg||!id)return
    const t=++ticket;clearWaveCandidates()
    try{
      const result=await get({requirement:id})
      if(t!==ticket)return
      highlight(result.items)
      reveal(result.items)
      details.replaceChildren(node('p',id+' · 対応要素 '+result.items.length+' 件'))
    }catch(e){if(t===ticket)details.textContent=e.message}
  }
  async function selectElement(id){
    const t=++ticket;clearWaveCandidates()
    highlight([]);paint.select(id)
    details.textContent='関連を取得中…'
    try{
      const result=await get({element:id})
      if(t!==ticket)return
      details.replaceChildren(node('strong',id))
      for(const item of result.items){
        for(const req of item.requirementIds){
          const b=node('button',req+' → 仕様');b.onclick=()=>chooseRequirement(req);details.append(b)
        }
        for(const anchor of item.anchors){
          const b=node('button',anchor.id+' → 原文')
          b.onclick=()=>window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{
            artifact:anchor.artifactId,span:anchor.span,relatedIds:item.requirementIds}}))
          details.append(b)
        }
        if(item.unresolvedAnchorIds.length)details.append(node('p','未解決: '+item.unresolvedAnchorIds.join(', ')))
      }
      if(!result.items.length)details.append(node('p','関連付け未登録'))
      const anchors=result.items.flatMap(item=>item.anchors)
      if(openWaveSignal&&anchors.some(a=>files.some(f=>f.id===a.artifactId&&f.artifactKind==='rtl'))){
        waveCandidates=mountDiagramWaveCandidates(details,{request,snapshot,files,anchors,
          openSignal:args=>openWaveSignal({...args,returnToDiagram:()=>{
            // Only restore the exact diagram visit that launched this waveform.
            if(!panel.open||t!==ticket||!byId.has(id))return false
            requestAnimationFrame(()=>{if(panel.open&&t===ticket)canvas.focus({preventScroll:true})})
            return true
          }})})
      }
    }catch(e){if(t===ticket)details.textContent=e.message}
  }
  async function load(){
    const t=++ticket;clearWaveCandidates()
    spatialOwner=null;spatial=null;lastViewportKey='';viewportList.replaceChildren();viewportStatus.textContent=''
    boundsCache.clear()
    if(paintFrame){cancelAnimationFrame(paintFrame);paintFrame=0}
    svg=null;box=null;byId=new Map();mapped=new Set();paint=createDiagramPaint(byId)
    canvas.replaceChildren();details.replaceChildren()
    if(!file.value){details.textContent='登録済みSVG回路図がありません。';return}
    details.textContent='取得中…'
    try{
      const data=await get()
      if(t!==ticket)return
      const parsed=new DOMParser().parseFromString(data.svg,'image/svg+xml')
      if(parsed.querySelector('parsererror'))throw Error('SVGを解析できません。')
      const nextSvg=document.importNode(parsed.documentElement,true)
      const nextMapped=new Set(data.mapped), nextById=new Map()
      const prefix='sael-diagram-'+file.value+'-'
      // Walk the detached tree in bounded slices. A new file selection cancels
      // the old preparation before it can replace the current diagram.
      const walker=document.createTreeWalker(nextSvg,NodeFilter.SHOW_ELEMENT)
      let el=nextSvg, visited=0
      while(el){
        if(el.id){
          const id=el.id;el.setAttribute('id',prefix+id);el.dataset.diagramId=id;nextById.set(id,el)
          if(nextMapped.has(id)){el.setAttribute('tabindex','0');el.setAttribute('role','button');el.setAttribute('aria-label',id)}
        }
        for(const attr of [...el.attributes]){
          const match=attr.value.match(/^url\(#([A-Za-z_][A-Za-z0-9_.-]*)\)$/)
          if(match)el.setAttribute(attr.name,'url(#'+prefix+match[1]+')')
        }
        if(++visited%1024===0){
          await new Promise(resolve=>requestAnimationFrame(resolve))
          if(t!==ticket)return
        }
        el=walker.nextNode()
      }
      if(t!==ticket)return
      svg=nextSvg;byId=nextById;mapped=nextMapped;paint=createDiagramPaint(byId)
      original=svg.getAttribute('viewBox').trim().split(/[ ,]+/).map(Number)
      box=[...original];canvas.append(svg)
      if(viewportPanel.open)indexDiagram(svg,mapped,original)
      $('info').textContent=(data.viewId||'SVG')+' · rev '+data.revision+(data.stale?' · 要更新':'')+
        (data.missingElementIds?.length?' · 欠落要素 '+data.missingElementIds.length:'')
      $('info').title=(data.missingElementIds||[]).join(', ')
      details.textContent=data.stale?'原文変更後のため関連付けは無効です。':'要素を選択してください。'
      let drag=null,moved=false
      svg.addEventListener('wheel',e=>{e.preventDefault();zoom(e.deltaY<0?.8:1.25,point(e))},{passive:false})
      svg.onpointerdown=e=>{if(e.button===0){drag={x:e.clientX,y:e.clientY,rect:svg.getBoundingClientRect(),box:[...box]};moved=false}}
      svg.onpointermove=e=>{
        if(!drag||!e.buttons)return
        if(Math.abs(e.clientX-drag.x)+Math.abs(e.clientY-drag.y)<4&&!moved)return
        moved=true
        const rect=drag.rect, scale=Math.min(rect.width/drag.box[2],rect.height/drag.box[3])
        if(!Number.isFinite(scale)||scale<=0)return
        box=[drag.box[0]-(e.clientX-drag.x)/scale,drag.box[1]-(e.clientY-drag.y)/scale,drag.box[2],drag.box[3]]
        applyBox()
      }
      svg.onpointerup=svg.onpointerleave=()=>{drag=null}
      svg.onclick=e=>{
        if(moved){moved=false;return}
        let el=e.target
        while(el&&el!==svg){if(mapped.has(el.dataset?.diagramId)){selectElement(el.dataset.diagramId);return}el=el.parentNode}
      }
      svg.onkeydown=e=>{
        if(e.key!=='Enter'&&e.key!==' ')return
        let el=e.target
        while(el&&el!==svg){
          if(mapped.has(el.dataset?.diagramId)){e.preventDefault();selectElement(el.dataset.diagramId);return}
          el=el.parentNode
        }
      }
      if(requirement()&&!data.stale)highlightRequirement()
    }catch(e){if(t===ticket)details.textContent=e.message}
  }
  button.onclick=()=>{panel.show();load()}
  $('close').onclick=()=>panel.close()
  panel.onclose=()=>{ticket++;spatialOwner=null;spatial=null;lastViewportKey=''
    clearTimeout(viewportTimer);viewportTimer=0;clearWaveCandidates()}
  file.onchange=load
  $('fit').onclick=()=>{if(original){box=[...original];applyBox()}}
  $('in').onclick=()=>zoom(.8)
  $('out').onclick=()=>zoom(1.25)
  $('highlight').onclick=highlightRequirement
  window.addEventListener('sael:requirement-change',()=>{if(panel.open)highlightRequirement()})
  return id=>{
    if(!diagrams.some(f=>f.id===id))return
    file.value=id
    if(!panel.open)panel.show()
    load()
  }
}
