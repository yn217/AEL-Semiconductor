import {request as fetch} from './connection.mjs'
export function setupReviewExport(snapshot,getCurrent){
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','レビュー出力')
  dialog.innerHTML=`<form><header><strong>レビュー出力</strong><button type="button" data-close>閉じる</button></header>
    <p>要求文、受入条件、リンク理由、検証状態を含みます。設計情報の共有先を確認してください。</p>
    <label>要求 ID（1行に1件）<textarea data-ids rows="4" required></textarea></label>
    <label>形式 <select data-kind><option value="html">HTML</option><option value="markdown">Markdown</option>
      <option value="json">JSON</option><option value="csv">CSV</option></select></label>
    <label>基準 run ID（任意）<input data-run></label>
    <button>ファイルを出力</button><p data-status role="status"></p></form>`
  document.body.append(dialog)
  const find=s=>dialog.querySelector(s), status=find('[data-status]')
  document.getElementById('export-open').onclick=()=>{
    find('[data-ids]').value=getCurrent()?.id||''
    status.textContent=''
    dialog.showModal()
  }
  find('[data-close]').onclick=()=>dialog.close()
  find('form').onsubmit=async event=>{
    event.preventDefault()
    const requirements=find('[data-ids]').value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean)
    const kind=find('[data-kind]').value, runId=find('[data-run]').value.trim()
    const button=find('form button:not([type])')
    button.disabled=true;status.textContent='出力を準備中…'
    try{
      const response=await fetch('/api/v1/review-export',{method:'POST',headers:{
        'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'
      },body:JSON.stringify({snapshotId:snapshot.snapshotId,requirements,kind,...(runId?{runId}:{})})})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'出力できません。')
      const blob=new Blob([result.data.text],{type:'text/plain;charset=utf-8'})
      const url=URL.createObjectURL(blob), a=document.createElement('a')
      a.href=url;a.download='sael-review.'+(kind==='markdown'?'md':kind)
      a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
      status.textContent='出力を準備しました。'
    }catch(error){status.textContent=error.message}
    finally{button.disabled=false}
  }
}
