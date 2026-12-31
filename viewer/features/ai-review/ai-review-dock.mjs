import {renderAiEvidenceComparison} from './ai-judgment-evidence.mjs'
import {aiDockPlacement,aiDockLayoutState,aiDockAvailableWidth,clampAiDockSize,aiDockArrivalMode} from './ai-dock-placement.mjs'
import {renderJudgmentList} from './ai-judgment-list.mjs'
import {createAiReviewSelection} from './ai-review-selection.mjs'
import {createAiDecisionSession,judgmentAnswerIdentity,immutableJudgment,blindReviewView} from './ai-judgment-evidence.mjs'
import {createHumanFirstSession} from './human-first-session.mjs'
import {captureKeyedFocus} from '../../components/accessibility.mjs'
// Read-only list of AI judgments and their grounds. No input fields, no network
// access and no approval path; results stay in this page session.
export function setupAiReviewDock(toggle,workspace,{snapshot,openEvidence}){
  const panel=document.createElement('aside')
  panel.id='ai-review-dock';panel.hidden=true;panel.setAttribute('aria-label','AI判断一覧')
  toggle.setAttribute('aria-controls',panel.id);toggle.setAttribute('aria-expanded','false')
  const area=workspace.parentElement, results=new Map(), pending=new Set()
  const toggleLabel=toggle.textContent
  function syncPending(){
    toggle.textContent=toggleLabel+(pending.size?' · 新着 '+pending.size+' 対象':'')
  }
  const selection=createAiReviewSelection(snapshot,openEvidence)
  const decisionStorageKey=['sael:ai-decisions',snapshot.projectId,snapshot.snapshotId,snapshot.profileId].join(':')
  const saveDecisions=()=>{try{sessionStorage.setItem(decisionStorageKey,JSON.stringify(decisions.exportState()))}catch{}}
  const decisions=createAiDecisionSession(saveDecisions), humanFirst=createHumanFirstSession()
  const blindLanes=new Map(), blindMerges=new Map()
  try{
    decisions.restoreState(JSON.parse(sessionStorage.getItem(decisionStorageKey)||'{}'),
      key=>Array.isArray(key)&&key[0]===snapshot.snapshotId&&key[1]===snapshot.profileId)
  }catch{}
  const humanStorageKey=['sael:human-first',snapshot.projectId,snapshot.snapshotId,snapshot.profileId].join(':')
  const scopePrefix=[snapshot.snapshotId,snapshot.profileId,''].join('/')
  try{humanFirst.restoreState(JSON.parse(sessionStorage.getItem(humanStorageKey)||'[]'),s=>s.startsWith(scopePrefix))}catch{}
  function saveHuman(){try{sessionStorage.setItem(humanStorageKey,JSON.stringify(humanFirst.exportState()))}catch{}}
  const questionKey=humanStorageKey+':questions', questions=new Map()
  try{
    for(const [id,q] of JSON.parse(sessionStorage.getItem(questionKey)||'[]').slice(-50))
      if(typeof id==='string'&&q&&typeof q.text==='string'&&q.text.length<=4000)questions.set(id,q)
  }catch{}
  const saveQuestions=()=>{try{sessionStorage.setItem(questionKey,JSON.stringify([...questions].slice(-50)))}catch{}}
  let activeQuestion=null, revoked=false
  window.addEventListener('sael:permission-revoked',()=>{
    revoked=true;selection.revoke();decisions.clear();humanFirst.clear();blindLanes.clear();blindMerges.clear()
    questions.clear();activeQuestion=null
    try{sessionStorage.removeItem(humanStorageKey);sessionStorage.removeItem(questionKey);sessionStorage.removeItem(decisionStorageKey)}catch{}
    results.clear();pending.clear();syncPending();panel.replaceChildren();panel.hidden=true
    toggle.setAttribute('aria-expanded','false')
  },{once:true})
  let splitterEl=null
  area.after(panel)
  let requirement=null, pinned=null, follow=true, preferredPlacement='bottom', placement='bottom', maximized=false, size=280, rightSize=320
  let sourceFirst=false, revealed=new Set()
  const node=(tag,text)=>{const el=document.createElement(tag);el.textContent=text;return el}
  const button=(text,fn,focusKey=text)=>{const el=node('button',text);el.onclick=fn;el.dataset.focusKey=focusKey;return el}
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
  function minimumWorkspace(){return workspace.classList.contains('three-pane')?1126:756}
  function canPlaceRight(){return availableWidth()>=minimumWorkspace()+240}
  function layout(){
    // Width informs the suggestion. Only an explicit user action changes placement.
    const resolved=aiDockLayoutState(preferredPlacement,availableWidth(),minimumWorkspace()).placement
    if(resolved!==placement){placement=resolved;maximized=false}
    const displayedSize=displayedDockSize()
    const anchor=placement==='right'&&!maximized?workspace:area
    if(anchor.nextElementSibling!==panel)anchor.after(panel)
    panel.dataset.placement=placement;panel.classList.toggle('maximized',maximized)
    panel.style.setProperty('--ai-dock-size',displayedSize+'px')
  }
  function currentKey(){return pinned||key(requirement?.id||'')}
  function render(){
    selection.select(currentKey())
    if(panel.hidden)return
    const restoreFocus=captureKeyedFocus(panel), panelScroll=panel.scrollTop
    const previousScroll=panel.querySelector('.ai-dock-content')?.scrollTop??0
    const header=node('header',''), title=node('strong','AI判断一覧 · 実行証跡とは別管理')
    const right=button('右',()=>{preferredPlacement='right';maximized=false;save();layout();render()})
    right.disabled=!canPlaceRight()
    right.title=right.disabled?'比較領域の幅が不足しています':''
    right.dataset.aiRight='true'
    const bottom=button('下',()=>{preferredPlacement='bottom';maximized=false;save();layout();render()})
    const widthHint=node('span','比較領域の幅が不足しています。下側への切替を推奨します。')
    widthHint.dataset.aiWidthHint='true'
    widthHint.hidden=placement!=='right'||aiDockPlacement('right',availableWidth(),minimumWorkspace())==='right'
    const maximize=button(maximized?'元に戻す':'最大化',()=>{maximized=!maximized;layout();render()},'maximize')
    const close=button('閉じる',()=>{panel.hidden=true;toggle.setAttribute('aria-expanded','false');toggle.focus()})
    const followButton=button(follow?'選択に追従 ON':'対象を固定中',()=>{
      follow=!follow;pinned=follow?null:currentKey();render()
    },'follow')
    followButton.setAttribute('aria-pressed',String(follow))
    const task=button('AI実行の範囲を確認',()=>document.getElementById('ai-open')?.click())
    task.title='別の実行画面で送信先と範囲を確認します。ここでは送信しません。'
    const refresh=button('新しい回答を表示',()=>{
      const focused=document.activeElement===refresh
      render()
      if(focused)panel.querySelector('[data-focus-key="follow"]')?.focus({preventScroll:true})
    })
    refresh.dataset.aiRefresh='true';refresh.hidden=!pending.has(currentKey())
    const sourceMode=button(sourceFirst?'原文先行 ON':'原文先行 OFF',()=>{
      sourceFirst=!sourceFirst;revealed.clear();render()
    },'source-first')
    sourceMode.setAttribute('aria-pressed',String(sourceFirst))
    header.append(title,right,bottom,widthHint,maximize,followButton,sourceMode,task,refresh,close)
    pending.delete(currentKey());syncPending()
    const content=node('div','');content.className='ai-dock-content'
    const scope=currentKey(), allRows=results.get(scope)||[]
    const blind=blindReviewView(allRows,blindLanes.get(scope),blindMerges.get(scope)), rows=blind.rows
    const revision=selection.revision()
    const evidence=(finding,result)=>selection.open(revision,finding,result)
    content.append(node('p',follow?'対象 · '+(requirement?.id||'未選択'):'固定対象 · '+scope.split('/').at(-1)))
    if(blind.blind){
      content.append(node('p',blind.merged?'独立回答を比較中':'独立回答を個別表示中'))
      if(blind.merged){
        content.append(button('個別表示に戻す',()=>{blindMerges.delete(scope);render()}))
      }else{
        const lane=node('select','');lane.setAttribute('aria-label','独立回答')
        for(const item of blind.lanes){const option=node('option',item.label);option.value=item.id;lane.append(option)}
        lane.value=blind.lane;lane.onchange=()=>{blindLanes.set(scope,lane.value);render()}
        content.append(lane,button('独立回答の比較を開始',()=>{
          blindMerges.set(scope,blind.fingerprint);render()
        }))
      }
    }
    if(sourceFirst&&!revealed.has(scope)&&rows.length){
      content.append(node('p','主作業領域の原文と根拠を先に確認してください。'))
      const human=humanFirst.read(scope)
      if(human.initial)content.append(node('p','記録済みの初期判断 · '+human.initial.judgment))
      else{
        const label=node('label','人間の初期判断（任意）')
        const draft=node('textarea','');draft.value=human.draft;draft.maxLength=4000
        draft.dataset.focusKey='human-initial'
        const record=button('初期判断を記録',()=>{humanFirst.recordInitial(scope);saveHuman();render()})
        record.disabled=!draft.value.trim()
        draft.oninput=()=>{humanFirst.edit(scope,draft.value);saveHuman();record.disabled=!draft.value.trim()}
        label.append(draft);content.append(label,record)
      }
      content.append(button('AI判断を表示',()=>{revealed.add(scope);render()}))
    }else{
      if(sourceFirst&&humanFirst.read(scope).initial&&rows.length){
        const initial=humanFirst.read(scope).initial
        content.append(node('p','人間の初期判断 · '+initial.judgment))
        for(const row of rows){
          const answerId=judgmentAnswerIdentity(row)
          const history=humanFirst.history(scope,answerId)
          for(const record of history){
            content.append(node('p','記録済み · '+(row.modelId||'モデル不明')+' · '+record.recordedAt+' · '+record.judgment))
          }
          if(history.length&&!humanFirst.hasFollowupDraft(scope,answerId)){
            content.append(button('判断の改訂を開始',()=>{
              humanFirst.editFollowup(scope,answerId,history.at(-1).judgment);saveHuman();render()
            },'human-revise:'+answerId))
            continue
          }
          const label=node('label','AI開示後の判断 · '+(row.modelId||'モデル不明'))
          const draft=node('textarea','');draft.maxLength=4000
          draft.value=humanFirst.followupDraft(scope,answerId)
          draft.dataset.focusKey='human-followup:'+answerId
          const record=button('開示後の判断を記録',()=>{
            humanFirst.recordFollowup(scope,answerId,draft.value);saveHuman();render()
          },'human-record:'+answerId)
          record.disabled=!draft.value.trim()
          draft.oninput=()=>{humanFirst.editFollowup(scope,answerId,draft.value);saveHuman();record.disabled=!draft.value.trim()}
          label.append(draft);content.append(label,record)
        }
      }
      const ask=(row,claim)=>{
        const id=JSON.stringify([scope,judgmentAnswerIdentity(row),claim.id])
        if(!questions.has(id))questions.set(id,{text:''})
        activeQuestion={id,scope,row,claim};saveQuestions();render()
        panel.querySelector('[data-question-draft]')?.focus()
      }
      if(activeQuestion?.scope===scope){
        const q=activeQuestion, draft=questions.get(q.id)
        const box=node('section','')
        box.append(node('strong','追加質問 · '+q.claim.id),node('p',q.claim.statement||'対象主張'))
        const input=node('textarea','');input.dataset.questionDraft='true';input.maxLength=4000;input.value=draft.text
        const output=node('pre','')
        const preview=button('送信範囲をプレビュー',async()=>{
          const text=input.value.trim()
          if(!text)return
          preview.disabled=true
          try{
            const response=await fetch('/api/v1/ai-question-preview',{method:'POST',
              headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
              body:JSON.stringify({snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,
                requirementId:q.row.requirementId,targetRefs:q.row.targetRefs,
                question:('対象主張 '+q.claim.id+' · '+q.claim.statement+'\n'+text).slice(0,4000)})})
            const data=await response.json()
            if(!response.ok)throw Error(data.message||'質問の範囲を確認できません。')
            if(input.value.trim()!==text||activeQuestion!==q||revoked)return
            output.textContent=JSON.stringify(data,null,2)
          }catch(e){output.textContent=e.message}
          finally{preview.disabled=!input.value.trim()}
        })
        preview.disabled=!input.value.trim()
        input.oninput=()=>{draft.text=input.value;saveQuestions();output.textContent='';preview.disabled=!input.value.trim()}
        box.append(input,preview,button('閉じる',()=>{activeQuestion=null;render()}),output)
        content.append(box)
      }
      if(rows.length)content.append(renderAiEvidenceComparison(document,rows,{onEvidence:evidence,session:decisions,onAsk:ask}))
      // The raw answer can contain many findings. Mount it only when requested
      // so opening the comparison does not duplicate every evidence card.
      const raw=node('details','')
      raw.append(node('summary','回答詳細・引用一覧'))
      raw.ontoggle=()=>{
        if(raw.open&&!raw.dataset.loaded){
          raw.dataset.loaded='true'
          raw.append(renderJudgmentList(document,rows,{onEvidence:evidence}))
        }
      }
      content.append(raw)
    }
    const splitter=node('div','');splitter.className='ai-dock-splitter';splitter.tabIndex=0
    splitter.setAttribute('role','separator');splitter.setAttribute('aria-label','AI判断パネルの寸法')
    splitter.dataset.focusKey='splitter'
    splitter.setAttribute('aria-orientation',placement==='right'?'vertical':'horizontal')
    syncSplitter(splitter)
    splitter.onpointerdown=event=>{
      if(event.button!==0)return
      const vertical=placement==='right', startPointer=vertical?event.clientX:event.clientY
      const startSize=displayedDockSize()
      splitter.setPointerCapture(event.pointerId)
      splitter.onpointermove=moveEvent=>setDockSize(startSize+startPointer-(vertical?moveEvent.clientX:moveEvent.clientY),false)
      const endDrag=()=>{splitter.onpointermove=null;splitter.onpointerup=null;splitter.onpointercancel=null;save()}
      splitter.onpointerup=endDrag;splitter.onpointercancel=endDrag
    }
    splitter.onkeydown=event=>{
      const current=displayedDockSize(), [min,max]=dockBounds()
      const step={ArrowLeft:8,ArrowUp:8,ArrowRight:-8,ArrowDown:-8}[event.key]
      if(step){event.preventDefault();setDockSize(current+step,true)}
      else if(event.key==='Home'){event.preventDefault();setDockSize(min,true)}
      else if(event.key==='End'){event.preventDefault();setDockSize(max,true)}
    }
    splitterEl=splitter
    panel.replaceChildren(header,splitter,content)
    content.scrollTop=previousScroll
    panel.scrollTop=panelScroll
    restoreFocus()
  }
  function dockBounds(){
    return placement==='right'?[240,Math.max(240,Math.min(320,Math.floor(availableWidth()-minimumWorkspace())))]:[120,480]
  }
  function displayedDockSize(){
    const [min,max]=dockBounds()
    return clampAiDockSize(placement==='right'?rightSize:size,min,max)
  }
  function syncSplitter(el){
    const [min,max]=dockBounds()
    el.setAttribute('aria-valuemin',String(min));el.setAttribute('aria-valuemax',String(max))
    el.setAttribute('aria-valuenow',String(displayedDockSize()))
  }
  function setDockSize(next,commit){
    const [min,max]=dockBounds(), value=clampAiDockSize(next,min,max)
    if(placement==='right')rightSize=value;else size=value
    panel.style.setProperty('--ai-dock-size',value+'px')
    if(splitterEl)syncSplitter(splitterEl)
    if(commit)save()
  }
  function show(){if(revoked)return;panel.hidden=false;toggle.setAttribute('aria-expanded','true');layout();render()}
  toggle.onclick=()=>revoked?null:panel.hidden?(show()):(()=>{panel.hidden=true;toggle.setAttribute('aria-expanded','false')})()
  function refreshLayout(){
    if(panel.hidden)return
    const wasRight=placement==='right'
    layout()
    if(wasRight!==(placement==='right'))render()
    else if(splitterEl)syncSplitter(splitterEl)
    const right=panel.querySelector('[data-ai-right]')
    if(right){right.disabled=!canPlaceRight();right.title=right.disabled?'比較領域の幅が不足しています':''}
    const hint=panel.querySelector('[data-ai-width-hint]')
    if(hint)hint.hidden=placement!=='right'||canPlaceRight()
  }
  let frame=0
  const scheduleLayout=()=>{if(!frame)frame=requestAnimationFrame(()=>{frame=0;refreshLayout()})}
  new ResizeObserver(scheduleLayout).observe(area)
  new MutationObserver(scheduleLayout).observe(workspace,{attributes:true,attributeFilter:['class']})
  window.addEventListener('resize',scheduleLayout)
  window.addEventListener('sael:ai-review',({detail:result})=>{
    if(revoked||!result||result.snapshotId!==snapshot.snapshotId||result.profileId!==snapshot.profileId||!result.requirementId)return
    result=immutableJudgment(result)
    const scope=key(result.requirementId), rows=results.get(scope)||[]
    revealed.delete(scope)
    blindMerges.delete(scope)
    results.delete(scope);results.set(scope,[...rows.filter(r=>judgmentAnswerIdentity(r)!==judgmentAnswerIdentity(result)),result].slice(-20))
    if(results.size>20)results.delete(results.keys().next().value)
    pending.add(scope)
    if(pending.size>20)pending.delete(pending.values().next().value)
    syncPending()
    // A response must not open the dock, change the pinned target or steal focus.
    const mode=aiDockArrivalMode({hidden:panel.hidden,current:currentKey(),received:scope,
      focusInside:panel.contains(document.activeElement)})
    if(mode==='refresh')render()
    else if(mode==='defer'){
      const refresh=panel.querySelector('[data-ai-refresh]')
      if(refresh)refresh.hidden=false
    }
  })
  return {update(id){if(requirement?.id===id)return;requirement={id};if(follow)render()}}
}
