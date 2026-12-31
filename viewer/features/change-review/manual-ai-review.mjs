import {request} from '../../services/connection.mjs'

// Manual answers are checked by the local Core before entering the AI dock.
export function manualAiReview(snapshot,getCurrent,onShow=()=>{}){
  const panel=document.createElement('details'), title=document.createElement('summary')
  title.textContent='手動回答の検査・判断一覧へ表示';panel.append(title)
  const label=document.createElement('label'), input=document.createElement('textarea')
  label.textContent='回答 JSON';input.rows=6;input.maxLength=1000000;label.append(input)
  const role=document.createElement('select');role.setAttribute('aria-label','回答の役割')
  for(const [value,text] of [['generation','生成回答'],['independent_review','独立レビュー']]){
    const option=document.createElement('option');option.value=value;option.textContent=text;role.append(option)
  }
  const lane=document.createElement('input');lane.placeholder='pass ID';lane.value='manual'
  lane.setAttribute('aria-label','回答の pass ID')
  const check=document.createElement('button'), show=document.createElement('button'), status=document.createElement('p')
  check.textContent='ローカルで根拠を検査';show.textContent='AI判断一覧へ表示';show.disabled=true
  status.setAttribute('role','status');let validated=null, revision=0
  function reset(){revision++;validated=null;show.disabled=true;status.textContent=''}
  input.oninput=reset;role.onchange=reset;lane.oninput=reset
  window.addEventListener('sael:permission-revoked',()=>{
    reset();input.value='';input.disabled=role.disabled=lane.disabled=check.disabled=true
    status.textContent='読み取り権限が取り消されました。'
  },{once:true})
  check.onclick=async()=>{
    reset();const seq=revision, current=getCurrent()
    try{
      if(!current?.id)throw Error('対象要求を選択してください。')
      if(!lane.value.trim()||lane.value.trim().length>64)throw Error('pass ID を入力してください。')
      const answer=JSON.parse(input.value)
      if(answer.requirementId!==current.id||answer.snapshotId!==snapshot.snapshotId||answer.profileId!==snapshot.profileId)
        throw Error('回答の対象・snapshot・profile が現在の選択と異なります。')
      const response=await request('/api/v1/ai-review-view',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify({snapshotId:snapshot.snapshotId,
        items:[{answer,lane:lane.value.trim()}],viewLane:lane.value.trim(),merged:false})})
      const body=await response.json()
      if(!response.ok)throw Error(body.message||'回答を検査できません。')
      const item=body.data?.items?.[0]??body.items?.[0]
      if(!item||item.state!=='candidate')throw Error(item?.error||'現行版の有効な回答が必要です。')
      if(seq!==revision||getCurrent()?.id!==current.id)return
      validated={...item,reviewRole:role.value,passId:lane.value.trim()}
      status.textContent='根拠検査済み · '+item.modelId+' · '+item.inputDigest
      show.disabled=false
    }catch(error){if(seq===revision)status.textContent=error.message}
  }
  show.onclick=()=>{
    if(!validated||getCurrent()?.id!==validated.requirementId){reset();status.textContent='対象が変わりました。再検査してください。';return}
    window.dispatchEvent(new CustomEvent('sael:ai-review',{detail:validated}))
    status.textContent='AI判断一覧に追加しました。';show.disabled=true;validated=null
    onShow()
    const toggle=document.getElementById('ai-dock-toggle')
    if(toggle?.getAttribute('aria-expanded')!=='true')toggle?.click()
  }
  panel.append(label,lane,role,check,show,status);return panel
}
