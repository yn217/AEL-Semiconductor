import {compareJudgments,conclusionLabel} from './ai-judgment-compare.mjs'
import {aiDockPlacement,aiDockAvailableWidth,clampAiDockSize} from './ai-dock-placement.mjs'
import {renderJudgmentList} from './ai-judgment-list.mjs'
import {renderQuestionList} from './ai-question-list.mjs'
// Read-only list of AI judgments and their grounds. No input fields, no network
// access and no approval path; results stay in this page session.
export function setupAiReviewDock(toggle,workspace,{snapshot,openEvidence}){
  const panel=document.createElement('aside')
  panel.id='ai-review-dock';panel.hidden=true;panel.setAttribute('aria-label','AI判断一覧')
  toggle.setAttribute('aria-controls',panel.id);toggle.setAttribute('aria-expanded','false')
  const area=workspace.parentElement, results=new Map()
  let questions=[], splitterEl=null
  area.after(panel)
  let requirement=null, pinned=null, follow=true, preferredPlacement='right', placement='bottom', maximized=false, size=240, rightSize=280
  const node=(tag,text)=>{const el=document.createElement(tag);el.textContent=text;return el}
  const button=(text,fn)=>{const el=node('button',text);el.onclick=fn;return el}
  const key=id=>[snapshot.snapshotId,snapshot.profileId,id].join('/')
  const storageKey='sael:ai-dock:'+snapshot.projectId+':'+snapshot.profileId
  try{
    const settings=JSON.parse(localStorage.getItem(storageKey)||'{}')
    if(settings.placement==='right'||settings.placement==='bottom')preferredPlacement=settings.placement
    if(Number.isFinite(settings.size))size=Math.max(120,Math.min(480,settings.size))
    if(Number.isFinite(settings.rightSize))rightSize=Math.max(240,Math.min(320,settings.rightSize))
  }catch{}
  function save(){try{localStorage.setItem(storageKey,JSON.stringify({placement:preferredPlacement,size,rightSize}))}catch{}}
  function availableWidth(){
    const inFlowRight=panel.parentElement===area&&!panel.hidden&&panel.dataset.placement==='right'&&
      !panel.classList.contains('maximized')
    return aiDockAvailableWidth(workspace.getBoundingClientRect().width,
      inFlowRight?panel.getBoundingClientRect().width:0,inFlowRight)
  }
  function minimumWorkspace(){return workspace.classList.contains('three-pane')?1146:776}
  function canPlaceRight(){return availableWidth()>=minimumWorkspace()+240}
  function layout(){
    const resolved=aiDockPlacement(preferredPlacement,availableWidth(),minimumWorkspace())
    if(resolved!==placement){placement=resolved;maximized=false}
    const displayedSize=placement==='right'?Math.min(rightSize,Math.floor(availableWidth()-minimumWorkspace())):size
    const anchor=placement==='right'&&!maximized?workspace:area
    if(anchor.nextElementSibling!==panel)anchor.after(panel)
    panel.dataset.placement=placement;panel.classList.toggle('maximized',maximized)
    panel.style.setProperty('--ai-dock-size',displayedSize+'px')
  }
  function currentKey(){return pinned||key(requirement?.id||'')}
  function render(){
    if(panel.hidden)return
    const header=node('header',''), title=node('strong','AI判断一覧 · 実行証跡とは別管理')
    const right=button('右',()=>{preferredPlacement='right';maximized=false;save();layout();render()})
    right.disabled=!canPlaceRight()
    right.title=right.disabled?'比較領域の幅が不足しています':''
    right.dataset.aiRight='true'
    const bottom=button('下',()=>{preferredPlacement='bottom';maximized=false;save();layout();render()})
    const maximize=button(maximized?'元に戻す':'最大化',()=>{maximized=!maximized;layout();render()})
    const close=button('閉じる',()=>{panel.hidden=true;toggle.setAttribute('aria-expanded','false');toggle.focus()})
    const followButton=button(follow?'選択に追従 ON':'対象を固定中',()=>{
      follow=!follow;pinned=follow?null:currentKey();render()
    })
    followButton.setAttribute('aria-pressed',String(follow))
    header.append(title,right,bottom,maximize,followButton,close)
    const content=node('div','');content.className='ai-dock-content'
    const scope=currentKey(), rows=results.get(scope)||[]
    content.append(node('p',follow?'対象 · '+(requirement?.id||'未選択'):'固定対象 · '+scope.split('/').at(-1)))
    if(rows.length>1){
      const comparison=compareJudgments(rows), box=node('section','')
      box.className='ai-judgment-compare';box.append(node('strong','複数AI判断の比較（多数決・自動承認なし）'))
      if(comparison.inputDiffers)box.append(node('p','入力版が異なる回答があります。異なる版の値は比較せず別群で表示します。'))
      for(const group of comparison.groups){
        box.append(node('p','入力 '+String(group.inputDigest).slice(0,12)+' · '+conclusionLabel[group.conclusion]+' · '+group.models.join(', ')))
        if(group.unlocated)box.append(node('p','位置未確認の根拠 · '+group.unlocated+' 件'))
        for(const item of group.evidence){
          const detail=node('details',''), heading=node('summary',(item.shared?'共通参照 ':'参照差 ')+item.artifactId+' L'+
            item.span.startLine+'–'+item.span.endLine+' · '+item.models.join(', '))
          detail.append(heading)
          for(const finding of item.findings)detail.append(node('p',finding.model+' · '+(finding.category||'分類不明')+
            ' · '+(finding.severity||'重大度不明')+'\n'+(finding.issue||'')+'\n影響 '+(finding.impact||'')))
          box.append(detail)
        }
      }
      content.append(box)
    }
    content.append(renderJudgmentList(document,rows,{onEvidence:openEvidence}))
    content.append(renderQuestionList(document,questions.filter(q=>q.requirementId===scope.split('/').at(-1))))
    const splitter=node('div','');splitter.className='ai-dock-splitter';splitter.tabIndex=0
    splitter.setAttribute('role','separator');splitter.setAttribute('aria-label','AI判断パネルの寸法')
    splitter.setAttribute('aria-orientation',placement==='right'?'vertical':'horizontal')
    syncSplitter(splitter)
    splitter.onpointerdown=event=>{
      if(event.button!==0)return
      const vertical=placement==='right', startPointer=vertical?event.clientX:event.clientY
      const startSize=vertical?rightSize:size
      splitter.setPointerCapture(event.pointerId)
      splitter.onpointermove=moveEvent=>setDockSize(startSize+startPointer-(vertical?moveEvent.clientX:moveEvent.clientY),false)
      const endDrag=()=>{splitter.onpointermove=null;splitter.onpointerup=null;splitter.onpointercancel=null;save()}
      splitter.onpointerup=endDrag;splitter.onpointercancel=endDrag
    }
    splitter.onkeydown=event=>{
      const current=placement==='right'?rightSize:size, [min,max]=dockBounds()
      const step={ArrowLeft:8,ArrowUp:8,ArrowRight:-8,ArrowDown:-8}[event.key]
      if(step){event.preventDefault();setDockSize(current+step,true)}
      else if(event.key==='Home'){event.preventDefault();setDockSize(min,true)}
      else if(event.key==='End'){event.preventDefault();setDockSize(max,true)}
    }
    splitterEl=splitter
    panel.replaceChildren(header,splitter,content)
  }
  function dockBounds(){
    return placement==='right'?[240,Math.max(240,Math.min(320,Math.floor(availableWidth()-minimumWorkspace())))]:[120,480]
  }
  function syncSplitter(el){
    const [min,max]=dockBounds()
    el.setAttribute('aria-valuemin',String(min));el.setAttribute('aria-valuemax',String(max))
    el.setAttribute('aria-valuenow',String(placement==='right'?rightSize:size))
  }
  function setDockSize(next,commit){
    const [min,max]=dockBounds(), value=clampAiDockSize(next,min,max)
    if(placement==='right')rightSize=value;else size=value
    panel.style.setProperty('--ai-dock-size',value+'px')
    if(splitterEl)syncSplitter(splitterEl)
    if(commit)save()
  }
  function show(){panel.hidden=false;toggle.setAttribute('aria-expanded','true');layout();render()}
  toggle.onclick=()=>panel.hidden?(show()):(()=>{panel.hidden=true;toggle.setAttribute('aria-expanded','false')})()
  function refreshLayout(){
    if(panel.hidden)return
    const wasRight=placement==='right'
    layout()
    if(wasRight!==(placement==='right'))render()
    const right=panel.querySelector('[data-ai-right]')
    if(right){right.disabled=!canPlaceRight();right.title=right.disabled?'比較領域の幅が不足しています':''}
  }
  let frame=0
  const scheduleLayout=()=>{if(!frame)frame=requestAnimationFrame(()=>{frame=0;refreshLayout()})}
  new ResizeObserver(scheduleLayout).observe(area)
  new MutationObserver(scheduleLayout).observe(workspace,{attributes:true,attributeFilter:['class']})
  window.addEventListener('resize',scheduleLayout)
  window.addEventListener('sael:ai-questions',({detail})=>{
    questions=Array.isArray(detail?.items)?detail.items:[];render()
  })
  window.addEventListener('sael:ai-review',({detail:result})=>{
    if(!result||result.snapshotId!==snapshot.snapshotId||result.profileId!==snapshot.profileId||!result.requirementId)return
    const scope=key(result.requirementId), rows=results.get(scope)||[]
    results.delete(scope);results.set(scope,[...rows.filter(r=>r.inputDigest!==result.inputDigest||r.modelId!==result.modelId),result].slice(-20))
    if(results.size>20)results.delete(results.keys().next().value)
    if(!follow||requirement?.id!==result.requirementId){follow=false;pinned=scope}
    show()
  })
  return {update(id){if(requirement?.id===id)return;requirement={id};if(follow)render()}}
}
