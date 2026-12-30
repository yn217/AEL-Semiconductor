import {contracts} from './scenario-contracts.mjs'
import {scenarioLinks} from './gui-scenario-links.mjs'

// Workflow membership is many-to-many. The acceptance ledger remains provisional.
export function scenarioTrace(id){
  return {workflows:workflows.filter(w=>w.scenarios.some(n=>scenarios[n-1]?.id===id)),
    obligations:scenarioLinks[id]||[]}
}

function traceDetails(id){
  const trace=scenarioTrace(id),detail=document.createElement('details')
  const summary=document.createElement('summary');summary.textContent='工程・受入義務の対応（候補）';detail.append(summary)
  const p=document.createElement('p');p.textContent=trace.workflows.map(w=>w.id+' '+w.name).join(' / ');detail.append(p)
  const groups=new Map()
  for(const o of trace.obligations){
    const id=o.microStepId, group=id.startsWith('step-')?'操作':id.startsWith('pane-')?'同時表示':
      id.startsWith('exception-')?'異常・分岐':id.startsWith('common-')?'共通条件':
      id.startsWith('preserved-')?'保持項目':'開始・判断・終了'
    if(!groups.has(group))groups.set(group,[])
    groups.get(group).push(o)
  }
  for(const [group,items] of groups){
    const section=document.createElement('details'), title=document.createElement('summary'), list=document.createElement('ul')
    title.textContent=group+' · '+items.length+' 件';section.append(title,list)
    for(const o of items){
      const li=document.createElement('li');li.textContent=`${o.microStepId} · ${o.componentId} · ${o.obligationId} · ${o.reviewState} — ${o.expected}`
      if(o.sourceAnchor){const anchor=document.createElement('small');anchor.textContent=' · '+o.sourceAnchor;li.append(anchor)}
      list.append(li)
    }
    detail.append(section)
  }
  return detail
}

// Tab-local drafts are bound to the exact project, profile and snapshot.
export function workflowDraftComparison(base,local,current){
  const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b)
  return Object.fromEntries(['state','note','refs'].map(key=>{
    const mine=local[key],theirs=current[key],original=base?.[key]
    const kind=equal(mine,theirs)?'same':!base?'conflict':
      equal(mine,original)?'current':equal(theirs,original)?'draft':'conflict'
    return [key,{kind,mine,theirs,original}]
  }))
}

export function createWorkflowDraftStore(storage,context){
  const key=['sael.workflow-drafts.v1',context.project,context.profile,context.snapshot]
    .concat(context.target?[context.target]:[]).map(encodeURIComponent).join(':')
  const data=new Map(), states=new Set(['IN_PROGRESS','BLOCKED','COMPLETE'])
  function fields(d){
    return d&&states.has(d.state)&&typeof d.note==='string'&&d.note.length<=4096&&Array.isArray(d.refs)&&
      d.refs.length<=100&&d.refs.every(r=>typeof r==='string'&&r.length<=256)
  }
  function valid(id,d){
    return typeof id==='string'&&/^SC-[0-9]{2}$/.test(id)&&d&&Number.isSafeInteger(d.version)&&d.version>=0&&
      fields(d)&&(d.base==null||fields(d.base))
  }
  try{
    const raw=storage?.getItem(key)
    if(raw&&raw.length<=600000){
      const parsed=JSON.parse(raw)
      if(parsed.schema===1&&Array.isArray(parsed.entries))
        for(const [id,d] of parsed.entries.slice(0,20))if(valid(id,d))data.set(id,d)
    }
  }catch{}
  function persist(){
    try{
      if(!storage)return false
      storage.setItem(key,JSON.stringify({schema:1,entries:[...data]}));return true
    }catch{return false}
  }
  return {
    get:id=>data.get(id),
    set(id,d,{requirePersistence=false}={}){
      if(!valid(id,d))return false
      data.delete(id);data.set(id,structuredClone(d))
      if(data.size>20)data.delete(data.keys().next().value)
      const saved=persist();return !requirePersistence||saved
    },
    delete(id,expected){
      if(arguments.length>1&&data.get(id)!==expected)return false
      const removed=data.delete(id);if(removed)persist();return removed
    }
  }
}

// A draft belongs to the selected design context, even when the scenario is shared.
export function workflowTargetKey(selection={}){
  return JSON.stringify([selection.instance||null,selection.requirement||null,
    selection.pattern||null,selection.checkpoint||null])
}
// Navigation uses existing viewer commands. Opening a workspace never records a decision.
export const workflows=[
  {id:'WF01',name:'仕様作成',scenarios:[1,2],next:['WF02','WF03']},
  {id:'WF02',name:'仕様レビュー',scenarios:[3,17],next:['WF01','WF03','WF04']},
  {id:'WF03',name:'仕様漏れ探索',scenarios:[3,4,5],next:['WF01','WF02','WF04','WF05']},
  {id:'WF04',name:'RTL確認',scenarios:[2,6,7,8],next:['WF01','WF03','WF05','WF08']},
  {id:'WF05',name:'検証計画',scenarios:[9,10],next:['WF03','WF06']},
  {id:'WF06',name:'検証実装確認',scenarios:[11,12],next:['WF05','WF07']},
  {id:'WF07',name:'検証結果分析',scenarios:[13,14],next:['WF01','WF04','WF05','WF06','WF08']},
  {id:'WF08',name:'受入・変更レビュー',scenarios:[15,16,18,19,20],next:[]}
]
export const workflowCategories=[
  {id:'specification',name:'仕様',workflows:['WF01','WF02','WF03']},
  {id:'design',name:'設計',workflows:['WF04']},
  {id:'verification',name:'検証',workflows:['WF05','WF06','WF07']},
  {id:'review',name:'レビュー',workflows:['WF08']}
]
// A scenario can belong to several workflows. Preserve the user's chosen
// workflow when restoring context or moving between related tasks.
export function workflowForScenario(number,preferred=null){
  return workflows.find(w=>w.id===preferred&&w.scenarios.includes(number))||
    workflows.find(w=>w.scenarios.includes(number))||null
}
export const scenarios=[
  ['新規IPの仕様書を作成する','上位仕様と制約を確認し、原文の選択範囲から要求の draft を作る。',[['選択を要求化','manual-requirement'],['仕様原文','index-preview-open']]],
  ['既存IPの仕様書とRTLを取り込む','プロジェクトの原本と版を確認し、取り込み台帳の未処理範囲を確認する。',[['プロジェクト','project-open'],['仕様書取り込み台帳','specification-inventory-open'],['原文棚卸し','source-inventory-open'],['仕様とRTL','mode-spec']]],
  ['仕様の未定義条件を発見する','未定義と到達不能を分けて原文を確認する。',[['決定表','decision-preview-open'],['原文マップ','source-map-open'],['人間レビュー','human-review-open']]],
  ['同時動作の仕様漏れを発見する','同時動作と例外の根拠を確認する。',[['動作組合せ','interaction-preview-open']]],
  ['複数サイクル動作の矛盾を発見する','順序と観測時点を確認する。',[['動作組合せ','interaction-preview-open'],['タイミング','timing-chart-open'],['形式検査','formal-verification-open']]],
  ['仕様に対応するRTLを確認する','要求から関連 RTL の範囲と根拠を確認する。',[['仕様とRTL','mode-spec']]],
  ['RTLから仕様を逆引きする','選択した RTL の関連要求を確認する。',[['仕様とRTL','mode-spec']]],
  ['RTLの実装漏れを発見する','未リンクと意味的不一致を分ける。',[['仕様とRTL','mode-spec'],['原子要求レビュー','atomic-review-open']]],
  ['仕様から検証項目を抽出する','仕様に基づく検証義務と期待値を確認する。',[['検証パタン','mode-verification']]],
  ['検証パタンの抜け漏れを確認する','未検証の義務を確認する。',[['網羅性','coverage-dashboard-open'],['検証パタン','mode-verification']]],
  ['検証パタンとUVMを照合する','刺激、観測、判定を確認する。',[['検証パタン','mode-verification'],['UVM 構造','uvm-structure-open']]],
  ['SVA・Checkerの不足を確認する','Checker と期待する判定を確認する。',[['SVA を比較','right-sva'],['形式検査','formal-verification-open']]],
  ['シミュレーションFAILを解析する','実測と期待値、実行版を確認する。',[['検証結果','mode-results'],['FAIL原因','failure-analysis-open'],['波形','waveform-open']]],
  ['カバレッジ不足の原因を確認する','不足の軸と残件を確認する。',[['網羅性','coverage-dashboard-open']]],
  ['仕様変更の影響を調査する','変更範囲と失効する証跡を確認する。',[['版の比較','diff-open']]],
  ['RTL変更による再検証対象を抽出する','影響する要求と検証対象を確認する。',[['版の比較','diff-open']]],
  ['AIに判断させ、その根拠を確認する','AI 候補の根拠を確認し、人間判断を分離する。',[['AI判断','ai-open'],['AIタスク計画','ai-planner-open'],['人間レビュー','human-review-open']]],
  ['IPの検証完了・受入を判断する','Gate と未完了事項を確認する。',[['網羅性','coverage-dashboard-open'],['人間レビュー','human-review-open']]],
  ['複数IP間の仕様整合性を確認する','IP 別の観点と関連仕様を確認する。',[['IP別観点','ip-perspective-open']]],
  ['中断した作業を再開する','保存済みの選択と版を照合して再開する。',[['前回の続き','resume-work']]]
].map(([name,goal,actions],i)=>({id:'SC-'+String(i+1).padStart(2,'0'),number:i+1,name,goal,actions}))

// A task without a required comparison pane keeps the user's current view.
export function nextWorkflowIds(workflowId){
  return [...(workflows.find(w=>w.id===workflowId)?.next||[])]
}

export function scenarioPane(number){
  return ({6:'rtl',7:'rtl',8:'rtl',9:'pattern',11:'pattern',12:'sva',13:'evidence'})[number]||null
}

function targetFor(id){
  return id==='resume-work'?document.querySelector('[data-resume]'):
    id==='right-sva'?document.getElementById('right-kind'):document.getElementById(id)
}
function openTarget(id){
  const target=targetFor(id)
  if(!target||target.disabled||target.hidden)return false
  if(id==='right-sva'){target.value='sva';target.dispatchEvent(new Event('change',{bubbles:true}))}
  else target.click()
  return true
}

function contractDetails(id){
  const detail=document.createElement('details'), summary=document.createElement('summary')
  summary.textContent='判断条件・終了条件';detail.append(summary)
  const list=document.createElement('dl')
  for(const [name,value] of Object.entries(contracts[id].fields)){
    const dt=document.createElement('dt'),dd=document.createElement('dd')
    dt.textContent=name;dd.textContent=value;list.append(dt,dd)
  }
  detail.append(list)
  return detail
}
export function setupWorkflowNavigator(button,{activate,context={}}={}){
  const storageKey=['sael.task-context',context.project,context.profile,context.snapshot].map(encodeURIComponent).join(':')
  let lastScenario=0,lastWorkflow=null
  let tabStorage=null
  try{tabStorage=globalThis.sessionStorage}catch{}
  const targetDrafts=new Map()
  const draftsForTarget=target=>{
    if(!targetDrafts.has(target))targetDrafts.set(target,createWorkflowDraftStore(tabStorage,{...context,target}))
    return targetDrafts.get(target)
  }
  async function progress(operation,scenario,extra={}){
    const response=await fetch('/api/v1/workflow-progress',{method:'POST',headers:{'Content-Type':'application/json',
      'X-SAEL-Session':context.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify({
        snapshot:context.snapshot,profile:context.profile,scenario,operation,...extra})})
    const data=await response.json()
    if(!response.ok)throw Object.assign(Error(data.error||'作業記録を取得できません'),{status:response.status})
    return data
  }
  try{
    const raw=sessionStorage.getItem(storageKey),saved=raw?JSON.parse(raw):null
    const number=typeof saved==='number'?saved:saved?.scenario
    if(scenarios.some(s=>s.number===number)){
      lastScenario=number;lastWorkflow=workflowForScenario(number,saved?.workflow)?.id||null
    }
  }catch{}
  const d=document.createElement('dialog');d.className='decision-preview'
  d.style.cssText='width:min(900px,94vw);max-width:94vw;max-height:90vh;overflow:auto'
  d.setAttribute('aria-label','作業ナビゲーション')
  d.innerHTML='<header><strong>作業ナビゲーション</strong> <button data-close>閉じる</button></header>'+
    '<p>工程は任意の順序で開始できます。操作は既存の比較画面を開きます。</p>'+
    '<label>工程 <select data-workflow></select></label> <label>作業 <select data-scenario></select></label>'+
    '<section data-description></section><section data-actions></section>'+
    '<button data-activate>作業コンテキストを開く</button><nav data-next></nav>'
  document.body.append(d)
  const $=s=>d.querySelector(s), wf=$('[data-workflow]'), sc=$('[data-scenario]')
  function option(select,id,label){const o=document.createElement('option');o.value=id;o.textContent=label;select.append(o)}
  function workflowOptions(category=null){
    wf.replaceChildren()
    if(!category)option(wf,'all','全工程')
    workflows.filter(w=>!category||category.workflows.includes(w.id)).forEach(w=>option(wf,w.id,w.id+' '+w.name))
  }
  workflowOptions()
  function selectScenario(number){
    sc.replaceChildren()
    const w=workflows.find(x=>x.id===wf.value)
    for(const s of scenarios.filter(s=>!w||w.scenarios.includes(s.number)))option(sc,s.number,s.id+' '+s.name)
    if(number&&[...sc.options].some(o=>o.value===String(number)))sc.value=String(number)
    render()
  }
  function render(){
    const s=scenarios.find(x=>x.number===Number(sc.value))
    const desc=$('[data-description]'), actions=$('[data-actions]'), next=$('[data-next]')
    desc.replaceChildren();actions.replaceChildren();next.replaceChildren()
    if(!s)return
    const p=document.createElement('p');p.textContent=s.goal
    const detail=contractDetails(s.id);detail.open=true;desc.append(p,detail,traceDetails(s.id))
    for(const [label,id] of s.actions){
      const target=targetFor(id), b=document.createElement('button')
      b.textContent=label;b.disabled=!target||target.disabled||target.hidden
      if(b.disabled)b.title='現在の対象では利用できません'
      b.onclick=()=>{d.close();openTarget(id)}
      actions.append(b,document.createTextNode(' '))
    }
    const w=workflows.find(x=>x.id===wf.value)
    for(const id of w?.next||[]){
      const n=workflows.find(x=>x.id===id), b=document.createElement('button')
      b.textContent=n.name;b.onclick=()=>{workflowOptions();wf.value=id;selectScenario()};next.append(b)
    }
  }
  wf.onchange=()=>selectScenario();sc.onchange=render
  function activateScenario(s,workflow){
    if(s){lastScenario=s.number
      lastWorkflow=workflow?.id||null
      try{sessionStorage.setItem(storageKey,JSON.stringify({scenario:lastScenario,workflow:lastWorkflow}))}catch{}
      if(d.open)d.close()
      activate?.(s.number)
      const goTo=number=>activateScenario(scenarios.find(x=>x.number===number),workflow)
      showTaskContext(s.number,()=>{button.click()},progress,draftsForTarget,workflow,openWorkflow,context,goTo)
      // Workflows with a dedicated tool open that tool on this explicit action.
      // A missing target remains visible as a limitation in the task banner.
      if(!scenarioPane(s.number)&&!openTarget(s.actions[0][1])){
        const notice=document.createElement('p');notice.setAttribute('role','status')
        notice.textContent='主作業は現在の対象で利用できません。対象または作業を選び直してください。'
        document.getElementById('active-task-context')?.append(notice)
      }
    }
  }
  $('[data-activate]').onclick=()=>{
    const s=scenarios.find(x=>x.number===Number(sc.value))
    if(s)activateScenario(s,workflows.find(w=>w.id===wf.value&&w.scenarios.includes(s.number))
      ||workflowForScenario(s.number,lastWorkflow))
  }
  function openWorkflow(id){
    const workflow=workflows.find(w=>w.id===id)
    if(!workflow)return false
    workflowOptions();wf.value=id
    selectScenario(workflow.scenarios[0])
    if(!d.open)d.showModal()
    return true
  }
  $('[data-close]').onclick=()=>d.close()
  button.onclick=()=>{workflowOptions();wf.value=lastWorkflow||'all';selectScenario(lastScenario||Number(sc.value));d.showModal()}
  return {openCategory(id){
    const category=workflowCategories.find(c=>c.id===id)
    if(!category)return false
    const previous=workflows.find(w=>w.id===wf.value)
    workflowOptions(category)
    wf.value=previous&&category.workflows.includes(previous.id)?previous.id:category.workflows[0]
    selectScenario(lastScenario||Number(sc.value))
    if(!d.open)d.showModal()
    return true
  }}
}

function showTaskContext(number,choose,progress,draftsForTarget,workflow,openWorkflow,context,goTo){
  const scenario=scenarios.find(s=>s.number===number)
  let host=document.getElementById('active-task-context')
  if(!host){
    host=document.createElement('section');host.id='active-task-context'
    host.setAttribute('aria-label','現在の作業')
    document.getElementById('work-mode').after(host)
  }
  host.hidden=false;host.replaceChildren()
  const targetKey=workflowTargetKey(context.getSelection?.())
  const drafts=draftsForTarget(targetKey)
  const targetProgress=(operation,scenario,extra={})=>progress(operation,scenario,{...extra,target:targetKey})
  const title=document.createElement('strong');title.textContent=scenario.id+' '+scenario.name+' '
  const selection=document.createElement('p');selection.setAttribute('aria-label','現在の対象と版')
  function updateSelection(){
    const s=context.getSelection?.()||{}
    selection.textContent=[context.project,context.profile,'版 '+(context.snapshot||'不明'),
      'IP instance '+(s.instance||'未指定'),'要求 '+(s.requirement||'未選択'),
      s.pattern?'パタン '+s.pattern:null,s.checkpoint?'確認点 '+s.checkpoint:null].filter(Boolean).join(' · ')
    host._updateTargetGuard?.(workflowTargetKey(s)===targetKey)
  }
  if(host._selectionUpdate){
    window.removeEventListener('sael:requirement-change',host._selectionUpdate)
    window.removeEventListener('sael:work-context-change',host._selectionUpdate)
  }
  host._selectionUpdate=updateSelection
  window.addEventListener('sael:requirement-change',updateSelection)
  window.addEventListener('sael:work-context-change',updateSelection)
  updateSelection()
  const detail=contractDetails(scenario.id)
  const controls=document.createElement('div')
  for(const [label,id] of scenario.actions){
    const b=document.createElement('button'),target=targetFor(id)
    b.textContent=label;b.disabled=!target||target.disabled||target.hidden
    b.onclick=()=>openTarget(id);controls.append(b,document.createTextNode(' '))
  }
  const switcher=document.createElement('button');switcher.textContent='作業を変更';switcher.onclick=choose
  const close=document.createElement('button');close.textContent='案内を閉じる';close.onclick=()=>{host.hidden=true}
  const next=document.createElement('nav');next.setAttribute('aria-label','次の工程')
  for(const id of nextWorkflowIds(workflow?.id)){
    const button=document.createElement('button')
    button.textContent=workflows.find(w=>w.id===id).name
    button.onclick=()=>openWorkflow(id)
    next.append(button)
  }
  const panel=document.createElement('section')
  const targetNotice=document.createElement('p');targetNotice.hidden=true
  targetNotice.setAttribute('role','status')
  const reopen=document.createElement('button');reopen.textContent='現在の対象で記録を開く';reopen.hidden=true
  reopen.onclick=()=>showTaskContext(number,choose,progress,draftsForTarget,workflow,openWorkflow,context,goTo)
  panel.innerHTML='<strong>作業終了記録</strong> <span data-status role="status"></span>'+
    '<label>状態 <select data-state><option value="IN_PROGRESS">作業中</option>'+
    '<option value="BLOCKED">保留</option><option value="COMPLETE">手動完了</option></select></label> '+
    '<label>理由 <input data-note maxlength="4096"></label> '+
    '<label>根拠 ID（改行区切り） <textarea data-refs></textarea></label> '+
    '<button data-save disabled>記録</button> <button data-save-next disabled>記録して次へ</button> '+
    '<button data-hold-next disabled>下書きを保持して次へ</button> <button data-reload>入力を破棄して再取得</button>'+
    '<button type="button" data-compare>最新記録と比較</button>'+
    '<section data-conflict hidden><pre data-latest></pre><div data-merge-fields></div><button type="button" data-rebase>比較結果を下書きに反映</button></section>'
  const q=s=>panel.querySelector(s), status=q('[data-status]'), save=q('[data-save]')
  const saveNext=q('[data-save-next]'), order=workflow?.scenarios||scenarios.map(s=>s.number)
  const nextNumber=order[order.indexOf(number)+1]
  saveNext.hidden=!nextNumber
  const holdNext=q('[data-hold-next]');holdNext.hidden=!nextNumber
  let targetCurrent=true,recordReady=false,busy=false,conflicted=false
  function updateButtons(){
    holdNext.disabled=!targetCurrent||!recordReady||busy
    save.disabled=!targetCurrent||!recordReady||busy||conflicted;saveNext.disabled=save.disabled
  }
  host._updateTargetGuard=same=>{
    targetCurrent=same;targetNotice.hidden=same;reopen.hidden=same
    targetNotice.textContent=same?'':'対象が変わりました。入力は元の対象の下書きとして保持します。'
    updateButtons()
  }
  host._updateTargetGuard(true)
  let version=null, latest=null, base=null
  let request=0
  const values=r=>({state:r.state,note:r.note,refs:[...r.refs]})
  function fill(r){version=r.version;base=r.base===undefined?values(r):r.base
    recordReady=true;q('[data-state]').value=r.state;q('[data-note]').value=r.note
    q('[data-refs]').value=r.refs.join('\n');conflicted=false;updateButtons()}
  function draft(){return {version,base,state:q('[data-state]').value,note:q('[data-note]').value,
    refs:q('[data-refs]').value.split('\n').map(x=>x.trim()).filter(Boolean)}}
  function showMerge(r){
    const area=q('[data-merge-fields]');area.replaceChildren()
    const choices={}
    for(const [key,diff] of Object.entries(workflowDraftComparison(base,draft(),r))){
      const row=document.createElement('p')
      row.textContent=key+' · '+({same:'一致',current:'最新版のみ',draft:'下書きのみ',conflict:'要選択'}[diff.kind])+
        ' · 旧版 '+JSON.stringify(diff.original??null)+' / 最新 '+JSON.stringify(diff.theirs)+' / 下書き '+JSON.stringify(diff.mine)
      if(diff.kind==='conflict'){
        const select=document.createElement('select')
        for(const [value,label] of [['','選択してください'],['draft','下書き'],['current','最新版']]){
          const option=document.createElement('option');option.value=value;option.textContent=label;select.append(option)
        }
        choices[key]=select;row.append(select)
      }
      area.append(row)
    }
    return choices
  }
  let mergeChoices={}
  function conflict(r){
    latest=r;conflicted=true;updateButtons()
    mergeChoices=showMerge(r)
    q('[data-conflict]').hidden=false
    q('[data-latest]').textContent='最新版 '+r.version+' · '+r.state+'\n'+r.note+'\n'+r.refs.join('\n')
    status.textContent='保存競合。最新版と入力を比較してください。'
  }
  panel.oninput=event=>{
    if(version!==null&&event.target.matches('[data-state],[data-note],[data-refs]')){
      drafts.set(scenario.id,draft())
      if(latest&&conflicted)mergeChoices=showMerge(latest)
    }
  }
  async function saveRecord(advance=false){
    if(!targetCurrent||!recordReady||busy||conflicted)return
    const data=draft(),savedDraft=drafts.get(scenario.id),ticket=++request;busy=true;updateButtons()
    const fields=[q('[data-state]'),q('[data-note]'),q('[data-refs]'),q('[data-reload]')]
    fields.forEach(el=>el.disabled=true)
    try{const {base:ignored,...record}=data
      const r=await targetProgress('write',scenario.id,record);drafts.delete(scenario.id,savedDraft)
      if(ticket!==request)return
      if(host.contains(panel)){fill(r);status.textContent='記録済み（承認・検証結果とは別）'
        if(advance&&nextNumber&&targetCurrent)goTo(nextNumber)}
    }catch(e){if(host.contains(panel)){status.textContent=e.message;save.disabled=!targetCurrent
      if(e.status===409){try{const r=await targetProgress('read',scenario.id);if(host.contains(panel))conflict(r)}catch{}}}}
    finally{busy=false;fields.forEach(el=>el.disabled=false);updateButtons()}
  }
  save.onclick=()=>saveRecord()
  saveNext.onclick=()=>saveRecord(true)
  holdNext.onclick=()=>{
    if(!targetCurrent||!recordReady||busy||!nextNumber)return
    if(!drafts.set(scenario.id,draft(),{requirePersistence:true})){
      status.textContent='下書きをこのタブに保存できません。現在の対象を維持します。';return
    }
    goTo(nextNumber)
  }
  q('[data-reload]').onclick=async()=>{
    if(busy)return
    if(drafts.get(scenario.id)&&!window.confirm('未保存の入力を破棄して再取得しますか？'))return
    const ticket=++request;busy=true;updateButtons();status.textContent='再取得中…'
    const fields=[q('[data-state]'),q('[data-note]'),q('[data-refs]'),q('[data-reload]'),q('[data-compare]')]
    fields.forEach(el=>el.disabled=true)
    try{const r=await targetProgress('read',scenario.id)
      if(ticket!==request||!host.contains(panel))return
      drafts.delete(scenario.id);latest=null;q('[data-conflict]').hidden=true;fill(r);status.textContent='再取得しました'
    }catch(e){if(ticket===request&&host.contains(panel))status.textContent=e.message}
    finally{busy=false;fields.forEach(el=>el.disabled=false);updateButtons()}
  }
  q('[data-compare]').onclick=async()=>{
    if(busy)return
    const ticket=++request;busy=true;updateButtons();status.textContent='最新版を取得中…'
    try{
      const r=await targetProgress('read',scenario.id)
      if(ticket!==request||!host.contains(panel))return
      if(r.version!==version)conflict(r)
      else {q('[data-conflict]').hidden=true;latest=null;conflicted=false;updateButtons();status.textContent='同じ版です'}
    }catch(e){if(ticket===request&&host.contains(panel))status.textContent=e.message}
    finally{busy=false;updateButtons()}
  }
  q('[data-rebase]').onclick=()=>{
    if(!latest||busy)return
    if(Object.values(mergeChoices).some(select=>!select.value)){
      status.textContent='競合する項目の採用内容を選択してください。';return
    }
    const comparison=workflowDraftComparison(base,draft(),latest),merged={}
    for(const [key,diff] of Object.entries(comparison))
      merged[key]=(diff.kind==='current'||mergeChoices[key]?.value==='current')?diff.theirs:diff.mine
    const current=latest
    fill({...merged,version:current.version,base:values(current)})
    drafts.set(scenario.id,draft());latest=null
    q('[data-conflict]').hidden=true;conflicted=false;updateButtons();status.textContent='入力を最新版に引き継ぎました。内容を確認して記録してください。'
  }
  host.append(title,switcher,close,selection,targetNotice,reopen,controls,next,panel,detail)
  status.textContent='取得中…'
  targetProgress('read',scenario.id).then(r=>{
    if(!host.contains(panel))return
    const pending=drafts.get(scenario.id);fill(pending?{...pending,base:pending.base??null}:r)
    if(pending&&pending.version!==r.version)conflict(r)
    else status.textContent=pending?'このタブの未保存入力を復元しました。':'手動記録'
  }).catch(e=>{if(host.contains(panel))status.textContent=e.message})
}
