// Review exported candidates locally before explicitly publishing a draft.
import {request} from '../../services/connection.mjs'
export function setupEdaImport(root,snapshot){
  root.innerHTML='<p>候補と根拠 JSON を原報告から再計算して照合します。公開後も draft のままです。</p>'+
    '<label>候補 JSON <input data-import-run type="file" accept=".json,application/json"></label>'+
    '<label>根拠 JSON <input data-import-summary type="file" accept=".json,application/json"></label>'+
    '<button data-import-review>照合して確認</button><p data-import-status role="status"></p>'+
    '<pre data-import-preview></pre><fieldset data-import-confirm hidden><legend>draft の公開</legend>'+
    '<label>確認理由 <textarea data-import-reason maxlength="1000" rows="3"></textarea></label>'+
    '<label><input type="checkbox" data-import-ack> 内容を確認し、この draft を公開する</label>'+
    '<button data-import-publish disabled>確認済み draft を公開</button></fieldset>'+
    '<button data-import-reload hidden>新しい版を再読込</button>'
  const $=key=>root.querySelector('[data-import-'+key+']')
  let data=null,digest=null,revision=0
  function reset(){
    revision++;data=null;digest=null;$('confirm').hidden=true;$('ack').checked=false
    $('preview').textContent='';$('status').textContent='';$('publish').disabled=true
  }
  function enable(){$('publish').disabled=!digest||!$('ack').checked||!$('reason').value.trim()}
  $('run').onchange=reset;$('summary').onchange=reset
  $('ack').onchange=enable;$('reason').oninput=enable
  async function send(body){
    const response=await request('/api/v1/eda-candidate-import',{method:'POST',headers:{'Content-Type':'application/json',
      'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify(body)})
    const result=await response.json()
    if(!response.ok)throw Error(result.message||'照合できません。')
    return result
  }
  $('review').onclick=async()=>{
    reset();const rev=revision
    try{
      const files=[$('run').files[0],$('summary').files[0]]
      if(files.some(f=>!f)||files.reduce((n,f)=>n+f.size,0)>900000)throw Error('候補と根拠の JSON を選択してください。合計 900 KB 以下です。')
      const [candidate,summary]=await Promise.all(files.map(async f=>JSON.parse(await f.text())))
      const payload={snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,candidate,summary}
      $('status').textContent='原報告と照合中…'
      const result=await send({...payload,action:'review'});if(rev!==revision)return
      data=payload;digest=result.reviewDigest
      $('status').textContent=result.runId+' · '+result.selected+' 件 · '+result.state+' · 実行・承認は未確認'
      $('preview').textContent=JSON.stringify({artifactId:summary.artifactId,contentHash:summary.contentHash,
        request:summary.reviewRequest},null,2)
      $('confirm').hidden=false;enable()
    }catch(e){if(rev===revision)$('status').textContent=e.message}
  }
  $('publish').onclick=async()=>{
    if(!data||!digest||!$('ack').checked||!$('reason').value.trim())return
    $('publish').disabled=true;$('status').textContent='再照合して公開中…'
    try{
      const result=await send({...data,action:'publish',reviewDigest:digest,reason:$('reason').value,confirmed:true})
      digest=null;data=null;$('confirm').hidden=true;$('reload').hidden=false
      $('status').textContent=(result.written?'draft を公開しました。':'既存 draft を確認しました。')+' 新しい版を再読込してください。'
    }catch(e){digest=null;data=null;$('confirm').hidden=true;$('status').textContent=e.message+' 再度照合してください。'}
  }
  $('reload').onclick=()=>location.reload()
}
