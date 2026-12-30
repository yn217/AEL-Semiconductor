import {statusBadge,statusAxisList} from './status-badge.mjs'

const byId=id=>document.getElementById(id)
byId('theme').onchange=event=>document.body.classList.toggle('light',event.target.value==='light')
for(const [variant,label] of [['primary','判断を記録'],['secondary','判断を確認'],['quiet','詳細を表示'],['danger','下書きを破棄']]){
  const button=document.createElement('button')
  button.type='button';button.dataset.actionVariant=variant;button.textContent=label
  button.onclick=()=>{byId('feedback').textContent='表示例を選択しました · '+label}
  byId('actions').append(button,' ')
}
const disabled=document.createElement('button')
disabled.type='button';disabled.dataset.actionVariant='primary';disabled.disabled=true
disabled.textContent='記録（確認後に有効）';byId('actions').append(disabled)
for(const state of ['APPROVED','PASS','FAIL','STALE','PENDING','NOT_RUN','PARTIAL','LOADING','PERMISSION_DENIED','AI_CANDIDATE','UNKNOWN'])
  byId('badges').append(statusBadge(document,state),' ')
byId('axes').append(statusAxisList(document,{spec_definition:'REGISTERED',rtl_mapping:'DECISION_PROPOSED',
  semantic_match:'AI_CANDIDATE',execution:'NOT_RUN',human_approval:'PENDING'}))
