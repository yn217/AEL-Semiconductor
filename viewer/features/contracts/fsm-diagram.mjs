import {edgeViews,stateViews,graphPositions,graphEdges,graphViewportIndex} from '../operation-combination/fsm-editor.mjs'

let diagramId=0
const graphCache=new WeakMap()

function graphData(fsm,layout){
  let layouts=graphCache.get(fsm)
  if(!layouts){layouts=new WeakMap();graphCache.set(fsm,layouts)}
  if(layouts.has(layout))return layouts.get(layout)
  const positions=graphPositions(fsm,layout),states=new Map(stateViews(fsm).map(s=>[s.id,s]))
  const views=edgeViews(fsm),edges=new Map(graphEdges(fsm,positions,layout,views).map(e=>[e.id,e]))
  const incident=new Map()
  for(const e of views)for(const id of new Set([e.from,e.to])){
    if(!incident.has(id))incident.set(id,[])
    incident.get(id).push(e)
  }
  const data={positions,states,edges,incident,index:graphViewportIndex(positions,[...edges.values()])}
  layouts.set(layout,data);return data
}

// The SVG contains only the visible graph. Its spatial index is rebuilt after
// layout commits, and a drag updates just the incident edges until then.
export function diagram(fsm,layout,selected,onSelect,onLayout){
  const ns='http://www.w3.org/2000/svg',make=(tag,attrs={},text)=>{
    const el=document.createElementNS(ns,tag)
    for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v))
    if(text!=null)el.textContent=text
    return el
  }
  const svg=make('svg',{viewBox:'0 0 900 420','aria-label':'状態遷移図'})
  svg.style.cssText='width:100%;height:min(48vh,480px);border:1px solid #8795a5;touch-action:none;user-select:none'
  const markerId='fsm-arrow-'+(++diagramId),defs=make('defs')
  const marker=make('marker',{id:markerId,viewBox:'0 0 10 10',refX:9,refY:5,markerWidth:7,markerHeight:7,orient:'auto-start-reverse'})
  marker.append(make('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:'currentColor'}));defs.append(marker)
  const group=make('g'),notice=make('text',{x:10,y:410,'font-size':12,fill:'currentColor'})
  svg.append(defs,group,notice)
  const data=graphData(fsm,layout),{states,edges,incident,index}=data
  let positions=data.positions
  let vp={...layout.viewport},drag=null,frame=0
  const draw=()=>{
    frame=0
    const z=vp.zoom,bounds={left:(-vp.x-40)/z,right:(940-vp.x)/z,top:(-vp.y-40)/z,bottom:(460-vp.y)/z}
    const visible=index.query(bounds,{states:250,edges:400}),edgeSet=new Set(visible.edges),stateSet=new Set(visible.states)
    const moving=drag?.moved&&drag.state?drag.state:null,updated=new Map()
    if(moving){
      stateSet.add(moving)
      for(const view of incident.get(moving)||[]){
        const edge=graphEdges(fsm,positions,layout,[view])[0]
        if(edge){updated.set(edge.id,edge);edgeSet.add(edge.id)}
      }
    }
    const edgeIds=[...edgeSet].slice(0,400),stateIds=[...stateSet].slice(0,250)
    group.replaceChildren();group.setAttribute('transform',`translate(${vp.x} ${vp.y}) scale(${z})`)
    for(const id of edgeIds){
      const e=updated.get(id)||edges.get(id);if(!e)continue
      const g=make('g',{'data-edge':id,tabindex:0,role:'button','aria-label':e.label})
      const active=selected?.kind==='edge'&&selected.id===id
      g.append(make('path',{d:e.path,fill:'none',stroke:active?'#2583d9':'currentColor','stroke-width':active?3:1.5,'marker-end':`url(#${markerId})`}),
        make('path',{d:e.path,fill:'none',stroke:'transparent','stroke-width':14}),
        make('text',{x:e.labelX,y:e.labelY,'text-anchor':'middle',fill:'currentColor','font-size':12},e.label+(e.ordinal?' #'+e.ordinal:'')))
      group.append(g)
    }
    for(const id of stateIds){
      const s=states.get(id),p=positions[id];if(!s||!p)continue
      const g=make('g',{'data-state':id,tabindex:0,role:'button','aria-label':s.label})
      g.append(make('rect',{x:p.x-38,y:p.y-25,width:76,height:50,rx:12,fill:selected?.kind==='state'&&selected.id===id?'#bddcff':'var(--fsm-node-bg, #dce9f4)',stroke:'#42617b','stroke-width':s.initial?3:1.5}),
        make('text',{x:p.x,y:p.y+4,'text-anchor':'middle',fill:'#172b3d','font-size':13},s.label))
      group.append(g)
    }
    notice.textContent=visible.overflow||stateSet.size>250||edgeSet.size>400?'表示上限に達しました。拡大または移動してください。':''
  }
  const schedule=()=>{if(!frame)frame=requestAnimationFrame(draw)}
  const point=e=>{const p=svg.createSVGPoint();p.x=e.clientX;p.y=e.clientY;return p.matrixTransform(svg.getScreenCTM().inverse())}
  const selection=e=>{
    const state=e.target.closest('[data-state]')?.getAttribute('data-state'),edge=e.target.closest('[data-edge]')?.getAttribute('data-edge')
    return state?{kind:'state',id:state}:edge?{kind:'edge',id:edge}:null
  }
  svg.onkeydown=e=>{const s=selection(e);if(s&&(e.key==='Enter'||e.key===' ')){e.preventDefault();onSelect(s)}}
  svg.onpointerdown=e=>{
    if(e.button!==0)return
    const s=selection(e),p=point(e)
    drag={state:s?.kind==='state'?s.id:null,edge:s?.kind==='edge'?s.id:null,x:p.x,y:p.y,
      original:s?.kind==='state'?{...positions[s.id]}:{...vp},moved:false}
    svg.setPointerCapture(e.pointerId)
  }
  svg.onpointermove=e=>{
    if(!drag||drag.edge)return
    const p=point(e),dx=p.x-drag.x,dy=p.y-drag.y
    if(Math.abs(dx)+Math.abs(dy)>2)drag.moved=true
    if(!drag.moved)return
    if(drag.state){
      if(positions===data.positions)positions={...positions}
      positions[drag.state]={x:drag.original.x+dx/vp.zoom,y:drag.original.y+dy/vp.zoom}
    }
    else vp={...drag.original,x:drag.original.x+dx,y:drag.original.y+dy}
    schedule()
  }
  svg.onpointerup=()=>{
    if(!drag)return
    const d=drag;drag=null
    if(frame){cancelAnimationFrame(frame);frame=0}
    if(d.moved){onLayout({...layout,layoutRevision:(layout.layoutRevision||0)+1,nodePositions:positions,viewport:vp});return}
    if(d.state)onSelect({kind:'state',id:d.state})
    else if(d.edge)onSelect({kind:'edge',id:d.edge})
  }
  svg.onpointercancel=()=>{drag=null;positions=data.positions;vp={...layout.viewport};if(frame){cancelAnimationFrame(frame);frame=0};draw()}
  draw();return svg
}
