// Profile difference view: parameters, widths, instances, obligations and evidence from the snapshot-pinned API.
const LABEL={unknown:'未判定',notExecuted:'未実施',runPresent:'現行の実行あり(義務との対応は未確認)',notApplicable:'対象外',undecided:'適用未決'}

export function configurationRows(result){
  if(result.status!=='compared')return [{kind:'status',id:'status',cells:['未判定',result.reason||'比較できません']}]
  const rows=[]
  for(const p of result.parameters)rows.push({kind:'parameter',id:p.path+'#'+p.name,cells:[p.path+' '+p.name,p.change,String(p.base??'-'),String(p.target??'-')]})
  for(const w of result.widths)rows.push({kind:'width',id:w.path+'.'+w.port,cells:[w.path+'.'+w.port,w.change==='unknown'?'未判定':w.change,String(w.baseWidth??'未判定'),String(w.targetWidth??'未判定')]})
  for(const k of ['added','removed','unselected'])for(const path of result.instances[k])rows.push({kind:'instance',id:path,cells:[path,k,'','']})
  for(const path of result.unresolvedInstances||[])rows.push({kind:'instance',id:path,cells:[path,'未判定','','']})
  for(const o of result.obligations)rows.push({kind:'obligation',id:o.id,cells:[o.id,'',LABEL[o.base]||o.base,LABEL[o.target]||o.target]})
  for(const e of result.evidence)rows.push({kind:'evidence',id:e.id,cells:[e.id,e.freshness,'',e.counts?'現行':'現行ではない']})
  if(!rows.length)rows.push({kind:'status',id:'none',cells:['差分なし','','','']})
  return rows
}

export function setupConfigurationContract(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','構成差分')
  dialog.innerHTML='<header><strong>構成差分</strong><button data-close>閉じる</button></header>'+
    '<p>比較元スナップショットID: <input data-base size="66" aria-label="比較元スナップショットID"> <button data-run>比較</button></p>'+
    '<p role="status" data-status></p><div class="decision-scroll"><table><thead><tr><th>対象</th><th>変化</th><th>比較元</th><th>対象側</th></tr></thead><tbody></tbody></table></div>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  let active=null
  $('[data-close]').onclick=()=>dialog.close()
  $('[data-run]').onclick=async()=>{
    const base=$('[data-base]').value.trim(),status=$('[data-status]'),body=$('tbody')
    body.replaceChildren()
    if(!/^[a-f0-9]{64}$/.test(base)){status.textContent='比較元スナップショットIDが不正です';return}
    active?.abort()
    const controller=active=new AbortController()
    status.textContent='取得中…'
    try{
      const response=await request('/api/configuration-diff/'+base+'/'+snapshot.snapshotId,{signal:controller.signal})
      if(!response.ok)throw new Error(response.status===409?'スナップショットを再読込してください':'取得できません')
      const result=await response.json()
      status.textContent=result.status==='compared'?(result.partial?'一部のみ比較（未解決あり）':'比較済み'):'未判定: '+(result.reason||'')
      for(const row of configurationRows(result)){
        const tr=document.createElement('tr')
        tr.dataset.kind=row.kind;tr.dataset.id=row.id
        for(const text of row.cells){const td=document.createElement('td');td.textContent=text;tr.append(td)}
        body.append(tr)
      }
    }catch(error){if(error.name!=='AbortError')status.textContent=error.message}
  }
  button.onclick=()=>dialog.showModal()
}
