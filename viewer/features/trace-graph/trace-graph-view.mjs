// DOM view for the relation graph operations (docs/71 6.3). The state rules live in
// trace-graph.mjs; this module only renders them and forwards user operations.
import {createTraceGraph,laneOf,LANES,nodeKey,nodeReference} from './trace-graph.mjs'

const LANE_LABEL={spec:'仕様',rtl:'RTL',verification:'検証',evidence:'実行証跡',unknown:'種別未判定'}
const UNKNOWN='未判定'
const key=nodeKey
const directness=d=>d===true?'direct':d===false?'indirect':UNKNOWN
const shown=value=>value===undefined||value===null||value===''?UNKNOWN:String(value)
const reviewClass=e=>e.resolutionState==='stale'||e.reviewState==='stale'?'stale':
  e.reviewState==='approved'?'approved':['candidate','proposed','reproposed'].includes(e.reviewState)?'candidate':'unknown'

// host: {sourcesFor(ref), neighbors(ref), compare?(from,to,edge), openSource?(source), openReviewDrawer(edge)}
// nodes: root GraphNode list; current(): {snapshotId,profileId} the Workbench shows now.
export function mountTraceGraphView({root,doc=document,snapshotId,profileId,nodes,host,nodeBudget,current}){
  let compared=null, notice='', lastSelect=null, relationValue='', reviewValue='', saved=0
  const g=createTraceGraph({snapshotId,profileId,nodeBudget,host:{
    current,
    sourcesFor:ref=>host.sourcesFor(ref),
    neighbors:ref=>host.neighbors(ref),
    compare:(from,to,edge)=>{compared={from,to,traceId:edge.traceId};host.compare?.(from,to,edge)},
    openReviewDrawer:edge=>host.openReviewDrawer(edge)}})
  g.merge({snapshotId,profileId,nodes,edges:[]})

  const make=(tag,text,attrs={})=>{
    const n=doc.createElement(tag)
    if(text!==undefined&&text!==null)n.textContent=text
    for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v)
    return n
  }
  const button=(text,attrs,onclick)=>{const b=make('button',text,{type:'button',...attrs});b.onclick=onclick;return b}

  const controls=make('div',null,{role:'group','aria-label':'関係グラフの操作'})
  const relationSelect=make('select',null,{'data-graph-filter':'relation','aria-label':'関係種別で絞り込み'})
  const reviewSelect=make('select',null,{'data-graph-filter':'review','aria-label':'レビュー状態で絞り込み'})
  const expandButton=button('近傍を展開',{'data-graph-expand':''},()=>expand())
  const collapseButton=button('選択ノードを折畳',{'data-graph-collapse':''},()=>{
    if(lastSelect?.kind==='node')report(g.toggleCollapse(lastSelect.id));render()
  })
  const reviewButton=button('レビューを開く',{'data-graph-review':''},()=>{
    if(g.selection?.kind==='edge')g.requestApproval(g.selection.id)
  })
  const backButton=button('グラフへ戻る',{'data-graph-back':''},()=>back())
  const viewState=make('span',null,{'data-graph-view-state':'',role:'status'})
  const step=(name,label,change)=>button(label,{'data-graph-view':name},()=>{g.setView(change(g.view()));render()})
  controls.append(relationSelect,reviewSelect,expandButton,collapseButton,reviewButton,backButton,
    step('zoom-in','拡大',v=>({zoom:v.zoom*1.25})),step('zoom-out','縮小',v=>({zoom:v.zoom/1.25})),
    step('pan-left','左へ',v=>({panX:v.panX-40})),step('pan-right','右へ',v=>({panX:v.panX+40})),
    step('pan-up','上へ',v=>({panY:v.panY-40})),step('pan-down','下へ',v=>({panY:v.panY+40})),viewState)
  const noticeBox=make('p',null,{'data-graph-notice':'',role:'status'})
  const canvas=make('div',null,{'data-graph-canvas':''})
  const collapsedBox=make('div',null,{'data-graph-collapsed':''})
  const detail=make('div',null,{'data-graph-detail':'',role:'region','aria-label':'選択中の詳細'})
  const table=make('table',null,{'data-trace-graph-table':'','aria-label':'関係グラフの表'})
  root.replaceChildren(controls,noticeBox,canvas,collapsedBox,detail,table)

  const report=result=>{notice=result?.selectionHidden?result.message:''}
  relationSelect.onchange=()=>{
    relationValue=relationSelect.value
    report(g.setFilter({relationKinds:relationValue?new Set([relationValue]):null}));render()
  }
  reviewSelect.onchange=()=>{
    reviewValue=reviewSelect.value
    report(g.setFilter({reviewStates:reviewValue?new Set([reviewValue]):null}));render()
  }

  async function expand(){
    if(lastSelect?.kind!=='node')return
    notice='近傍を取得中…';render()
    const result=await g.expand(lastSelect.id)
    notice=result.state==='stale'?'版またはprofileが変わったため、近傍を表示しません。'
      :result.state==='error'?'近傍を取得できませんでした。再試行できます。'
      :result.unchanged?'この項目は展開済みです。':''
    render()
  }
  function openSource(source){
    g.leave();saved++
    host.openSource?.(source)
    render()
  }
  function back(){
    const result=g.back(current?.()||{snapshotId,profileId})
    if(result.ok){saved=Math.max(0,saved-1);lastSelect=g.selection;compared=null;report(result)}
    else notice=result.state==='stale'?'版またはprofileが変わったため、戻る状態を復元できません。'
      :'戻る状態がありません。'
    render()
    return result
  }
  function selectNode(id){
    const result=g.selectNode(id)
    lastSelect=result.ok?g.selection:null;compared=null
    notice=result.ok?'':'ノードが見つかりません（未判定）。'
    render()
  }
  function selectEdge(traceId){
    const result=g.selectEdge(traceId)
    lastSelect=result.ok?g.selection:null
    if(!result.ok){compared=null;notice='関連が見つかりません（未判定）。'}else notice=''
    render()
  }

  function sourceList(ref){
    const box=make('div',null,{'data-graph-sources':key(ref)})
    const sources=host.sourcesFor(ref)||[]
    if(!sources.length)box.append(make('p','関連原文は'+UNKNOWN+'です。',{'data-graph-unknown':''}))
    for(const source of sources)box.append(button(source.label||shown(source.id),{'data-graph-source':String(source.id??'')},()=>openSource(source)))
    if(host.hasMoreSources?.(ref)){
      const more=button('関連原文を追加取得',{'data-graph-source-more':''},async()=>{
        more.disabled=true
        try{await host.moreSources(ref);render()}
        catch{notice='関連原文を取得できませんでした。再試行してください。';render()}
      })
      box.append(more)
    }
    return box
  }
  const label=ref=>g.nodes.get(key(ref))?.label??key(ref)

  function renderDetail(){
    detail.replaceChildren()
    const sel=g.selection
    if(!sel){detail.append(make('p','ノードまたは関連を選択してください。'));return}
    if(sel.kind==='node'){
      const node=g.nodes.get(sel.id)
      detail.append(make('strong',shown(node?.label)),make('p','関連原文'),sourceList(nodeReference(node)))
      return
    }
    const edge=g.edges.get(sel.id)
    if(!edge){detail.append(make('p','選択中の関連は'+UNKNOWN+'です。'));return}
    detail.append(make('strong',edge.traceId+' · '+directness(edge.direct)),
      make('p','役割 · '+shown(edge.role)),
      make('p','関連付け理由 · '+(edge.rationale?.trim()||'未登録')),
      make('p','解決状態 · '+shown(edge.resolutionState)))
    for(const [name,ref] of [['起点',edge.from],['終点',edge.to]]){
      const side=make('section',null,{'data-graph-compare':name==='起点'?'from':'to'})
      side.append(make('strong',name+' · '+label(ref)),sourceList(ref))
      detail.append(side)
    }
  }

  function fillOptions(select,values,current,all){
    select.replaceChildren(make('option',all,{value:''}))
    for(const v of values)select.append(make('option',v,{value:v}))
    select.value=current
  }

  function render(){
    const edges=g.visibleEdges(), nodesShown=g.visibleNodes()
    const allEdges=[...g.edges.values()]
    fillOptions(relationSelect,[...new Set(allEdges.map(e=>e.relation).filter(Boolean))].sort(),relationValue,'関係種別: すべて')
    fillOptions(reviewSelect,[...new Set(allEdges.map(e=>e.reviewState).filter(Boolean))].sort(),reviewValue,'レビュー状態: すべて')
    const selNode=lastSelect?.kind==='node', selEdge=g.selection?.kind==='edge'
    expandButton.disabled=!selNode;collapseButton.disabled=!selNode
    reviewButton.disabled=!selEdge;backButton.disabled=saved===0
    const v=g.view()
    viewState.textContent='拡大 '+v.zoom.toFixed(2)+' · 位置 '+v.panX+','+v.panY
    canvas.setAttribute('data-zoom',String(v.zoom));canvas.setAttribute('data-pan-x',String(v.panX))
    canvas.setAttribute('data-pan-y',String(v.panY))
    canvas.setAttribute('style','transform:translate('+v.panX+'px,'+v.panY+'px) scale('+v.zoom+')')

    const hidden=g.selectionNotice()
    const messages=[notice||(hidden.selectionHidden?hidden.message:'')]
    if(g.partial)messages.push('部分表示 · 未取得 '+g.partial.remaining+' 件')
    noticeBox.textContent=messages.filter(Boolean).join(' / ')

    canvas.replaceChildren()
    const lanes=[...LANES,'unknown']
    for(const lane of lanes){
      const members=nodesShown.filter(n=>laneOf(n.kind)===lane).sort((a,b)=>String(a.label).localeCompare(String(b.label)))
      if(!members.length)continue
      const column=make('div',null,{'data-lane':lane})
      column.append(make('h4',LANE_LABEL[lane]))
      for(const n of members){
        const b=button(shown(n.label)+(n.quality?'':' · 品質'+UNKNOWN),{'data-node-id':n.id,
          'aria-pressed':String(g.selection?.kind==='node'&&g.selection.id===n.id)},()=>selectNode(n.id))
        column.append(b)
      }
      canvas.append(column)
    }
    const selected=g.selection
    if(selected){
      const incident=edges.filter(e=>selected.kind==='edge'?e.traceId===selected.id:
        key(e.from)===selected.id||key(e.to)===selected.id)
      const paths=make('div',null,{'data-graph-selected-paths':'','aria-label':'選択中の関連'})
      for(const e of incident){
        const state=e.resolutionState==='stale'?'失効':({approved:'承認済み',candidate:'候補',proposed:'候補',stale:'失効'})[e.reviewState]||UNKNOWN
        paths.append(button(label(e.from)+' → '+label(e.to)+' · '+shown(e.relation)+' · '+state+
          (e.direct===false?' · 間接':''),{'data-graph-path':e.traceId,'data-review-state':e.reviewState||'unknown',
            'data-graph-review-class':reviewClass(e)},()=>selectEdge(e.traceId)))
      }
      canvas.append(paths)
    }
    collapsedBox.replaceChildren()
    for(const id of g.collapsedIds())
      collapsedBox.append(button('折畳中: '+shown(g.nodes.get(id)?.label)+' を戻す',{'data-graph-restore':id},()=>{
        report(g.toggleCollapse(id));render()
      }))

    table.replaceChildren()
    const head=make('tr');for(const h of ['関連','起点','終点','関係','役割','レビュー状態','解決状態','直接性'])head.append(make('th',h))
    table.append(head)
    for(const e of edges){
      const tr=make('tr',null,{'data-trace-id':e.traceId,'data-graph-review-class':reviewClass(e)})
      const first=make('td');first.append(button(e.traceId,{'data-edge-id':e.traceId,
        'aria-pressed':String(g.selection?.kind==='edge'&&g.selection.id===e.traceId)},()=>selectEdge(e.traceId)))
      tr.append(first,make('td',label(e.from)),make('td',label(e.to)),make('td',shown(e.relation)),make('td',shown(e.role)),
        make('td',shown(e.reviewState)),make('td',shown(e.resolutionState)),make('td',directness(e.direct)))
      table.append(tr)
    }
    renderDetail()
  }
  render()
  return {graph:g,render,selectNode,selectEdge,expand,back,savedCount:()=>saved,compared:()=>compared}
}
