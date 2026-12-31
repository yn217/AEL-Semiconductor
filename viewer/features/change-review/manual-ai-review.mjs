import {request} from '../../services/connection.mjs'

export function manualQuestionBundle(snapshot,getCurrent){
  const panel=document.createElement('details'), title=document.createElement('summary')
  title.textContent='手動質問の根拠パッケージ';panel.append(title)
  const question=document.createElement('textarea');question.rows=3;question.maxLength=4000
  question.setAttribute('aria-label','質問')
  const refs=document.createElement('input');refs.placeholder='TR-... , TR-...'
  refs.setAttribute('aria-label','対象リンク ID（任意）')
  const preview=document.createElement('button'), download=document.createElement('button'), output=document.createElement('pre')
  preview.textContent='質問と根拠を確認';download.textContent='確認した JSON を保存';download.disabled=true
  let bundle=null, revision=0, target=null
  function reset(){revision++;bundle=null;download.disabled=true;output.textContent=''}
  question.oninput=refs.oninput=reset
  window.addEventListener('sael:permission-revoked',()=>{
    reset();question.value=refs.value='';question.disabled=refs.disabled=preview.disabled=true
  },{once:true})
  preview.onclick=async()=>{
    reset();const seq=revision,current=getCurrent()
    try{
      if(!current?.id||!question.value.trim())throw Error('対象要求と質問が必要です。')
      const response=await request('/api/v1/ai-question-preview',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify({snapshotId:snapshot.snapshotId,
        profileId:snapshot.profileId,requirementId:current.id,targetRefs:refs.value.split(',').map(s=>s.trim()).filter(Boolean),
        question:question.value.trim()})})
      const data=await response.json()
      if(!response.ok)throw Error(data.message||'根拠を確認できません。')
      if(seq!==revision||getCurrent()?.id!==current.id)return
      bundle=data;target=current.id;output.textContent=JSON.stringify(data,null,2);download.disabled=false
    }catch(error){if(seq===revision)output.textContent=error.message}
  }
  download.onclick=()=>{
    if(!bundle||getCurrent()?.id!==target){reset();output.textContent='対象が変わりました。再確認してください。';return}
    const answerTemplate={snapshotId:bundle.snapshotId,profileId:bundle.profileId,requirementId:bundle.requirementId,
      targetRefs:bundle.targetRefs,modelLabel:'',verdict:'insufficient',summary:'',findings:[],limitations:[],counterevidence:[]}
    const url=URL.createObjectURL(new Blob([JSON.stringify({bundle,answerTemplate},null,2)],{type:'application/json'}))
    const link=document.createElement('a');link.href=url;link.download='sael-ai-question.json';link.click()
    setTimeout(()=>URL.revokeObjectURL(url),1000)
  }
  panel.append(question,refs,preview,download,output);return panel
}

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
