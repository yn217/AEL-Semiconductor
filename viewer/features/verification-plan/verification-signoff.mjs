const LABEL={pass:'合格',fail:'不合格',incomplete:'未完了',NA:'対象外'}

export function signoffSummary(report){
  const findings=Array.isArray(report.auditFindings)?report.auditFindings:[]
  return {
    gate:LABEL[report.overall]||'未判定',
    signed:report.signedOff===true,
    scope:report.scopeApprovalCurrent===true,
    missing:Array.isArray(report.missingStages)?report.missingStages:[],
    findings:findings.map(f=>[f.code,f.field].filter(Boolean).join(' · ')||'未判定'),
    baseline:report.baseline||{}
  }
}

// Color is never the only cue: status text and a data attribute are always present.
export function renderGateTable(rows,{onSelect}={}){
  const table=document.createElement('table')
  table.setAttribute('aria-label','Signoff gate表')
  table.innerHTML='<thead><tr><th>IP</th><th>profile</th><th>gate</th><th>状態</th><th>分子/分母</th>'+
    '<th>未達</th><th>根拠</th><th>責任者</th><th>リスク</th></tr></thead>'
  const body=document.createElement('tbody')
  for(const r of rows){
    const tr=document.createElement('tr')
    tr.dataset.gate=r.gateRef;tr.dataset.status=r.status;tr.tabIndex=0
    const cells=[r.ip,r.profile,r.gateRef,LABEL[r.status]||'unknown',r.ratio,
      r.unmet.join(', '),r.evidenceRefs.join(', '),r.ownerRef,r.riskRefs.join(', ')]
    for(const c of cells){const td=document.createElement('td');td.textContent=c||'未設定';tr.append(td)}
    tr.onclick=()=>onSelect?.(r.gateRef)
    tr.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();onSelect?.(r.gateRef)}}
    body.append(tr)
  }
  table.append(body)
  return table
}

export function renderGateDetails(host,gate,rows,{onNavigate}={}){
  host.replaceChildren()
  const doc=host.ownerDocument
  const add=(parent,tag,text)=>{const el=doc.createElement(tag);el.textContent=text;parent.append(el);return el}
  const button=(parent,label,action)=>{const el=add(parent,'button',label);el.type='button';el.onclick=action;return el}
  add(host,'h3',`Gate ${gate}`)
  if(!rows?.length){add(host,'p','義務の根拠がありません。');return}
  const list=add(host,'div','')
  const detail=add(host,'section','')
  const show=row=>{
    detail.replaceChildren()
    add(detail,'h4',`義務 ${row.obligationRef}`)
    if(row.checkpointRef)button(detail,`checkpoint ${row.checkpointRef}`,()=>checkpoint(row))
    else add(detail,'p','checkpoint 未設定')
    button(detail,'義務一覧に戻る',()=>detail.replaceChildren())
  }
  const checkpoint=row=>{
    detail.replaceChildren()
    add(detail,'h4',`checkpoint ${row.checkpointRef}`)
    for(const [label,ref] of [['仕様原文',row.sourceAnchor],['コード',row.codeRef],
      ...(row.evidenceRefs||[]).map(ref=>['証跡',ref])]){
      if(!ref){add(detail,'p',`${label} 未設定`);continue}
      if(label==='証跡'){
        button(detail,`${label} ${ref}`,()=>{
          const related=rows.filter(r=>r.evidenceRefs?.includes(ref))
          detail.replaceChildren();add(detail,'h4',`証跡 ${ref}`)
          for(const r of related)button(detail,`義務 ${r.obligationRef}`,()=>show(r))
        })
      }else{
        button(detail,`${label} ${ref}`,()=>{
          if(onNavigate){onNavigate(ref);return}
          window.dispatchEvent(new CustomEvent('sael:anchor-jump',{detail:{id:ref}}))
        })
      }
    }
    button(detail,`義務 ${row.obligationRef} に戻る`,()=>show(row))
  }
  for(const row of rows)button(list,`義務 ${row.obligationRef}`,()=>show(row))
}

// Evaluate only the explicitly selected local document. Nothing is saved or signed here.
export function setupVerificationSignoff(button,{request,snapshot,jump}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.id='verification-signoff-view'
  dialog.style.cssText='width:min(1100px,94vw);max-width:94vw;max-height:90vh;overflow:auto'
  dialog.innerHTML='<header><strong>検証完了・Sign-off</strong><button data-close>閉じる</button></header>'+
    '<p>版固定した sign-off JSON を読み込み、ゲートと証跡を確認します。判定の保存や承認は行いません。</p>'+
    '<label>評価文書 <input type="file" accept=".json,application/json" data-file></label>'+
    '<button data-evaluate>評価</button> <button data-export disabled>結果を出力</button>'+
    '<p role="status" data-status></p><section data-summary aria-label="Sign-off の確認事項"></section><div data-table></div><section data-detail></section>'
  document.body.append(dialog)
  const returnButton=document.createElement('button')
  returnButton.type='button';returnButton.hidden=true
  returnButton.textContent='Sign-off ゲートへ戻り再評価'
  returnButton.style.cssText='position:fixed;bottom:20px;right:20px;z-index:20'
  document.body.append(returnButton)
  const q=s=>dialog.querySelector(s)
  let report=null, generation=0
  q('[data-close]').onclick=()=>dialog.close()
  q('[data-file]').onchange=()=>{
    generation++;report=null;q('[data-export]').disabled=true
    q('[data-table]').replaceChildren();q('[data-summary]').replaceChildren();q('[data-detail]').textContent='';q('[data-status]').textContent=''
  }
  q('[data-evaluate]').onclick=async()=>{
    const file=q('[data-file]').files[0], current=++generation
    report=null;q('[data-export]').disabled=true;q('[data-table]').replaceChildren();q('[data-summary]').replaceChildren();q('[data-detail]').textContent=''
    if(!file||file.size>900000){q('[data-status]').textContent='900 KB 以下の JSON を選択してください。';return}
    q('[data-status]').textContent='評価中…'
    try{
      const inputDocument=JSON.parse(await file.text())
      const response=await request('/api/v1/signoff-preview',{method:'POST',
        headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshot:snapshot.snapshotId,document:inputDocument})})
      if(!response.ok)throw Error('評価できませんでした ('+response.status+')')
      const data=await response.json()
      if(current!==generation)return
      if(data.snapshotId!==snapshot.snapshotId||data.profileId!==snapshot.profileId)throw Error('版が一致しません')
      report=data.report
      const summary=signoffSummary(report), host=q('[data-summary]')
      q('[data-status]').textContent='ゲート判定 '+summary.gate+' · '+(summary.signed?'Sign-off 済み':'Sign-off 未成立')+' · 入力文書のプレビュー'
      for(const [label,value] of [
        ['対象版',summary.baseline.snapshotId||'未設定'],
        ['profile',(summary.baseline.profileRefs||[]).join(', ')||'未設定'],
        ['採用基準',summary.baseline.policyVersion||'未設定'],
        ['範囲承認',summary.scope?'現行版で確認済み':'未確認'],
        ['不足工程',summary.missing.join(', ')||'報告なし'],
        ['証跡監査',summary.findings.join(' / ')||'指摘報告なし']
      ]){
        const line=document.createElement('p');line.textContent=label+' · '+value;host.append(line)
      }
      q('[data-table]').append(renderGateTable(data.table,{onSelect:id=>{
        renderGateDetails(q('[data-detail]'),id,data.details[id]||[],{onNavigate:async ref=>{
          if(!jump){q('[data-status]').textContent='原文への移動機能がありません。';return}
          const navigated=await jump(ref)
          if(!navigated){q('[data-status]').textContent='原文 anchor を解決できません · '+ref;return}
          dialog.close();returnButton.hidden=false
        }})
      }}))
      q('[data-export]').disabled=false
    }catch(error){if(current===generation)q('[data-status]').textContent=error.message}
  }
  q('[data-export]').onclick=()=>{
    if(!report)return
    const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}))
    const a=document.createElement('a');a.href=url;a.download='signoff-preview.json';a.click();URL.revokeObjectURL(url)
  }
  returnButton.onclick=()=>{
    returnButton.hidden=true;dialog.showModal()
    // The previous report remains visible only until the current input is evaluated again.
    q('[data-evaluate]').click()
  }
  button.onclick=()=>{returnButton.hidden=true;dialog.showModal()}
}
