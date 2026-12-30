// Navigation to existing engineering tools. Opening a tool never changes a review.
export const engineeringWorkspaces=[
  {id:'GUI-015',issue:657,name:'検証結果分析',actions:[['回帰管理','regression-management-open'],['実行証跡','evidence'],['FAIL原因','failure-analysis-open'],['波形','waveform-open']]},
  {id:'GUI-016',issue:658,name:'変更影響',actions:[['版の比較・影響','diff-open'],['検証パタン','pattern'],['人間レビュー','human-review-open']]},
  {id:'GUI-017',issue:659,name:'網羅性管理',actions:[['網羅性と残件','coverage-dashboard-open'],['検証パタン','pattern'],['原文 Coverage Map','source-map-open']]},
  {id:'GUI-018',issue:660,name:'形式検査',actions:[['形式検査','formal-verification-open'],['SVA比較','sva'],['RTL比較','rtl']]},
  {id:'GUI-019',issue:661,name:'AI判断支援',actions:[['AI判断の根拠','ai-dock-toggle'],['AI候補','ai-open'],['人間レビュー','human-review-open']]},
  {id:'GUI-020',issue:662,name:'AI実行管理',actions:[['タスク計画','ai-planner-open'],['生成キュー','ai-generation-toggle']]},
  {id:'GUI-021',issue:663,name:'人間レビュー',actions:[['レビューキュー','human-review-open'],['仕様とRTL','rtl'],['実行証跡','evidence']]},
  {id:'GUI-022',issue:664,name:'回路図・波形連携',actions:[['回路図','diagram-open'],['波形','waveform-open'],['タイミング','timing-chart-open']]}
]

const paneKinds=new Set(['rtl','pattern','sva','evidence'])
export function workspaceActionState(action,findTarget){
  if(paneKinds.has(action))return {available:true,kind:'pane'}
  const target=findTarget(action)
  return {available:!!target&&!target.disabled&&!target.hidden,kind:'tool'}
}

export function setupEngineeringWorkspaces(button,{getContext,selectPane,findTarget=id=>document.getElementById(id)}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','工程別ツール')
  dialog.style.cssText='width:min(760px,94vw);max-height:85vh;overflow:auto'
  const heading=document.createElement('h2');heading.textContent='工程別ツール'
  const context=document.createElement('p');context.setAttribute('role','status')
  const label=document.createElement('label');label.textContent='作業 '
  const select=document.createElement('select')
  for(const w of engineeringWorkspaces){
    const option=document.createElement('option');option.value=w.id;option.textContent=w.name
    select.append(option)
  }
  label.append(select)
  const actions=document.createElement('section'),close=document.createElement('button')
  close.textContent='閉じる';close.onclick=()=>dialog.close()
  dialog.append(heading,context,label,actions,close);document.body.append(dialog)
  function render(){
    const ctx=getContext()||{}
    context.textContent='Project '+(ctx.project||'未選択')+' · Snapshot '+(ctx.snapshot||'未確認')+
      ' · Profile '+(ctx.profile||'未確認')+' · 要求 '+(ctx.requirement||'未選択')
    actions.replaceChildren()
    const workspace=engineeringWorkspaces.find(w=>w.id===select.value)
    if(!workspace)return
    for(const [name,action] of workspace.actions){
      const state=workspaceActionState(action,findTarget),control=document.createElement('button')
      control.textContent=name;control.disabled=!state.available
      if(!state.available)control.title='現在のプロジェクトでは利用できません'
      control.onclick=()=>{
        const latest=workspaceActionState(action,findTarget)
        if(!latest.available)return render()
        dialog.close()
        if(latest.kind==='pane')selectPane(action)
        else findTarget(action).click()
      }
      actions.append(control,document.createTextNode(' '))
    }
  }
  select.onchange=render
  button.onclick=()=>{render();dialog.showModal()}
  return {open:issue=>{
    const workspace=engineeringWorkspaces.find(w=>w.issue===issue)
    if(workspace)select.value=workspace.id
    button.click()
  }}
}
