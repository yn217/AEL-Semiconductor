// Profile difference view: parameters, widths, instances, obligations and evidence from the snapshot-pinned API.
const LABEL={unknown:'未判定',notExecuted:'未実施',runPresent:'現行の実行あり(義務との対応は未確認)',notApplicable:'対象外',undecided:'適用未決',applicable:'対象',notPresent:'記録なし'}

export function configurationRows(result){
  const rows=[]
  if(result.status!=='compared')rows.push({kind:'status',id:'status',cells:['未判定',result.reason||'比較できません']})
  for(const p of result.parameters||[])rows.push({kind:'parameter',id:p.path+'#'+p.name,cells:[p.path+' '+p.name,p.change,String(p.base??'-'),String(p.target??'-')],
    detail:[p.baseOrigin&&'比較元の出所 '+p.baseOrigin,p.targetOrigin&&'対象側の出所 '+p.targetOrigin].filter(Boolean).join(' / ')})
  for(const w of result.widths||[])rows.push({kind:'width',id:w.path+'.'+w.port,cells:[w.path+'.'+w.port,w.change==='unknown'?'未判定':w.change,String(w.baseWidth??'未判定'),String(w.targetWidth??'未判定')],
    detail:[w.baseType&&'比較元 '+JSON.stringify(w.baseType),w.targetType&&'対象側 '+JSON.stringify(w.targetType)].filter(Boolean).join(' / ')})
  for(const k of ['added','removed','changed','unselected'])for(const entry of result.instances?.[k]||[]){
    const path=typeof entry==='string'?entry:entry.path
    rows.push({kind:'instance',id:path,cells:[path,k,typeof entry==='string'?'':JSON.stringify(entry.base),typeof entry==='string'?'':JSON.stringify(entry.target)]})
  }
  for(const path of result.unresolvedInstances||[])rows.push({kind:'instance',id:path,cells:[path,'未判定','','']})
  for(const o of result.obligations||[])rows.push({kind:'obligation',id:o.id,anchors:o.targetAnchors||[],cells:[o.id,'',LABEL[o.base]||o.base,LABEL[o.target]||o.target]})
  for(const r of result.requirements||[])rows.push({kind:'requirement',id:r.id,anchors:r.targetRecord?.sourceAnchorRefs||[],cells:[r.id,r.change,LABEL[r.base]||r.base,LABEL[r.target]||r.target],
    detail:[r.baseRecord?.condition,r.targetRecord?.condition].filter(Boolean).join(' / ')})
  if(result.requirementsStatus==='unknown')rows.push({kind:'status',id:'requirements-unknown',cells:['要求適用性','未判定','要求一覧を取得できません','']})
  for(const e of result.evidence||[]){
    const value=(e.counts?'現行の実行記録':'義務への算入なし')+' / '+(LABEL[e.freshness]||e.freshness)+' / '+(e.result||'unknown')
    rows.push({kind:'evidence',id:e.side+'#'+e.id,anchors:e.side==='target'?e.sourceAnchorRefs||[]:[],cells:[e.id,'',e.side==='base'?value:'',e.side==='target'?value:'']})
  }
  if(!rows.length)rows.push({kind:'status',id:'none',cells:['差分なし','','','']})
  return rows
}

const FINDING_LABEL={unknown:'未判定',illegal:'非法',legal:'合法'}

export function findingRows(result){
  if(!result.findings.length)return [{kind:'status',id:'none',cells:['指摘なし']}]
  return result.findings.map(f=>{
    const target=f.kind==='parameter'?'パラメータ '+f.name:f.kind==='constraint'?'制約 '+(f.ref||f.index):'プロファイル '+f.name
    return {kind:f.kind,id:f.name||f.ref||String(f.index),anchors:f.anchorRefs||[],cells:[target,FINDING_LABEL[f.legalStatus]||f.legalStatus,[f.reason,f.detail].filter(Boolean).join(' / ')]}
  })
}

export function configurationAnchorMatches(rows,id){
  if(typeof id!=='string'||!id)return []
  return rows.filter(row=>(row.anchors||row.anchorRefs||[]).includes(id)).map(row=>row.id)
}

export function setupConfigurationContract(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','構成差分')
  dialog.innerHTML='<header><strong>構成差分</strong><button data-close>閉じる</button></header>'+
    '<section aria-label="不足・競合の根拠"><h3>不足・競合</h3><ul data-findings></ul></section>'+
    '<p>比較元スナップショットID: <input data-base size="66" aria-label="比較元スナップショットID"> <button data-run>比較</button></p>'+
    '<p role="status" data-status></p><div class="decision-scroll"><table><thead><tr><th>対象</th><th>変化</th><th>比較元</th><th>対象側</th></tr></thead><tbody></tbody></table></div>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  let active=null
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{active?.abort();active=null}
  $('[data-base]').addEventListener('input',()=>{
    active?.abort();active=null
    $('tbody').replaceChildren()
    $('[data-status]').textContent='比較元が変わりました。比較を実行してください。'
  })
  async function loadFindings(){
    const list=$('[data-findings]')
    list.replaceChildren()
    try{
      const response=await request('/api/configuration-findings/'+snapshot.snapshotId)
      if(!response.ok)throw new Error(response.status===409?'スナップショットを再読込してください':'根拠を取得できません')
      for(const row of findingRows(await response.json())){
        const li=document.createElement('li')
        li.dataset.kind=row.kind;li.dataset.id=row.id
        li.textContent=row.cells.join(' / ')
        li.anchorRefs=row.anchors||[]
        for(const id of li.anchorRefs){
          const link=document.createElement('button');link.textContent='原文 '+id
          link.onclick=()=>window.dispatchEvent(new CustomEvent('sael:anchor-jump',{detail:{id}}))
          li.append(link)
        }
        list.append(li)
      }
    }catch(error){list.replaceChildren(Object.assign(document.createElement('li'),{textContent:error.message}))}
  }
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
      if(controller.signal.aborted)return
      if(result.base?.snapshotId!==base||result.target?.snapshotId!==snapshot.snapshotId||
          result.target?.profileId!==snapshot.profileId){
        status.textContent='版またはprofileが一致しません。再読込してください。'
        return
      }
      status.textContent=result.status==='compared'?(result.partial?'一部のみ比較（未解決あり）':'比較済み'):'未判定: '+(result.reason||'')
      for(const row of configurationRows(result)){
        const tr=document.createElement('tr')
        tr.dataset.kind=row.kind;tr.dataset.id=row.id
        tr.anchorRefs=row.anchors||[]
        for(const text of row.cells){const td=document.createElement('td');td.textContent=text;tr.append(td)}
        for(const id of tr.anchorRefs){
          const link=document.createElement('button');link.textContent='原文 '+id
          link.onclick=()=>window.dispatchEvent(new CustomEvent('sael:anchor-jump',{detail:{id}}))
          tr.firstChild.append(link)
        }
        if(row.detail){const detail=document.createElement('small');detail.textContent=row.detail;tr.firstChild.append(detail)}
        body.append(tr)
      }
    }catch(error){if(error.name!=='AbortError')status.textContent=error.message}
  }
  window.addEventListener('sael:anchor-jump',event=>{
    if(!dialog.open)return
    const rows=[...$('[data-findings]').children,...$('tbody').children]
    const matches=new Set(configurationAnchorMatches(rows.map(row=>({id:row.dataset.id,anchorRefs:row.anchorRefs})),event.detail?.id))
    for(const row of rows){
      const selected=matches.has(row.dataset.id)
      row.setAttribute('aria-current',String(selected))
      if(selected)row.scrollIntoView({block:'nearest'})
    }
  })
  button.onclick=()=>{dialog.show();loadFindings()}
}
