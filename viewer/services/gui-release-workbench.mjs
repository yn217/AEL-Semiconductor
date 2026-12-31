export function setupGuiReleaseWorkbench(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','GUI 受入・移行')
  dialog.style.cssText='width:min(850px,94vw);max-height:90vh;overflow:auto'
  dialog.innerHTML='<header><strong>GUI 受入・移行</strong> <button data-close>閉じる</button></header>'+
    '<p data-context></p><p>評価結果は独立レビュー待ちとして記録します。復元は隔離先に配置します。</p>'+
    '<details><summary>利用評価の集計</summary><label>ローカル研究 JSON <input data-study></label> '+
    '<button data-study-run>集計を表示</button><div data-study-result></div></details>'+
    '<details><summary>受入試験候補</summary><button data-candidates>候補を読み込む</button><div data-candidate-result></div></details>'+
    '<label>評価 manifest のプロジェクト相対 JSON パス <input data-manifest></label> '+
    '<button data-preview>Gate 評価</button> <button data-save disabled>評価記録を保存</button> '+
    '<button data-switch-preview>切替・復旧順序を確認</button>'+
    '<hr><label>バックアップ対象 .sael/coverage/*.sqlite3（改行区切り）'+
    '<textarea data-paths rows="3"></textarea></label> '+
    '<button data-backup-preview>バックアップを確認</button> <button data-backup disabled>バックアップ作成</button>'+
    '<hr><label>バックアップ ID <input data-id></label> '+
    '<button data-restore-preview>復元内容を確認</button> <button data-restore disabled>隔離先へ復元</button>'+
    '<hr><label>操作理由 <input data-reason maxlength="1024"></label> '+
    '<button data-history>記録一覧</button><select data-reports aria-label="評価記録"></select> '+
    '<button data-report disabled>記録を表示</button><p data-status role="status"></p><div data-backup-warnings role="status"></div>'+
    '<pre data-result style="white-space:pre-wrap;overflow-wrap:anywhere;max-height:40vh;overflow:auto"></pre>'
  document.body.append(dialog)
  const q=name=>dialog.querySelector('[data-'+name+']')
  q('context').textContent=[snapshot.projectId,snapshot.profileId,snapshot.snapshotId].join(' · ')
  let revision=0, busy=false, prepared=null
  const show=value=>{
    q('result').textContent=JSON.stringify(value,null,2)
    const warnings=q('backup-warnings');warnings.replaceChildren()
    for(const backup of value?.migration?.evidence?.backups||[]){
      if(backup.missingSources?.length){
        const message=document.createElement('p')
        message.textContent='バックアップと隔離復元の証跡が不足しています。対象 '+backup.missingSources.join('、')
        warnings.append(message)
      }
      if(!backup.changedSources?.length)continue
      const message=document.createElement('p')
      message.textContent='現行DBがバックアップ後に変更されています。再バックアップと隔離先への復元確認が必要です。対象 '+backup.changedSources.join('、')
      warnings.append(message)
    }
  }
  function invalidate(){
    revision++;prepared=null
    for(const name of ['save','backup','restore'])q(name).disabled=true
  }
  for(const name of ['manifest','paths','id','reason'])q(name).addEventListener('input',invalidate)
  async function call(operation,payload={}){
    const response=await request('/api/v1/gui-release-workbench',{method:'POST',headers:{
      'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
      body:JSON.stringify({snapshot:snapshot.snapshotId,profile:snapshot.profileId,operation,payload,
        reason:q('reason').value.trim()})})
    const data=await response.json()
    if(!response.ok)throw Error(data.error||'操作を完了できません')
    return data
  }
  function bind(name,fn){
    q(name).onclick=async()=>{
      if(busy)return
      busy=true;const stamp=revision
      q('status').textContent='処理中…'
      try{await fn(stamp)}
      catch(error){q('status').textContent=error.message}
      finally{busy=false}
    }
  }
  function prepare(kind,payload,result,stamp,buttonName){
    if(stamp!==revision)return
    invalidate();prepared={kind,payload,token:result.previewDigest}
    q(buttonName).disabled=false;show(result);q('status').textContent='内容を確認してください'
  }
  function paths(){return q('paths').value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean)}
  let candidateRows=[],candidatePage=0
  function renderCandidates(){
    const root=q('candidate-result');root.replaceChildren()
    const issues=[...new Set(candidateRows.map(r=>r.issue))],select=document.createElement('select')
    select.setAttribute('aria-label','対象 Issue')
    const chosen=candidateRows.find(r=>r.issue===candidateIssue)?.issue||issues[0]
    for(const id of issues){const option=document.createElement('option');option.value=id;option.textContent='#'+id;select.append(option)}
    select.value=String(chosen);select.onchange=()=>{candidateIssue=Number(select.value);candidatePage=0;renderCandidates()}
    candidateIssue=chosen;root.append(select)
    const rows=candidateRows.filter(r=>r.issue===chosen),size=40
    const table=document.createElement('table'),head=document.createElement('tr')
    for(const label of ['Issue','ID','原文の試験項目','状態']){
      const cell=document.createElement('th');cell.textContent=label;head.append(cell)
    }
    table.append(head)
    for(const item of rows.slice(candidatePage*size,(candidatePage+1)*size)){
      const row=document.createElement('tr')
      for(const value of [item.issue,item.id,item.topic+(item.sourceRange?' · 原文範囲 '+item.sourceRange:''),item.state]){
        const cell=document.createElement('td');cell.textContent=value;row.append(cell)
      }
      table.append(row)
    }
    const nav=document.createElement('nav')
    for(const [label,delta,disabled] of [['前へ',-1,candidatePage===0],['次へ',1,(candidatePage+1)*size>=rows.length]]){
      const button=document.createElement('button');button.textContent=label;button.disabled=disabled
      button.onclick=()=>{candidatePage+=delta;renderCandidates()};nav.append(button)
    }
    nav.append(document.createTextNode(` ${candidatePage+1} / ${Math.max(1,Math.ceil(rows.length/size))}`))
    root.append(table,nav)
  }
  let candidateIssue=null
  bind('candidates',async()=>{
    const data=await call('acceptance-candidates');candidateRows=data.individualCandidates||data.candidates;candidatePage=0
    renderCandidates();q('status').textContent='候補一覧 · 個別期待値と実行結果は未確定'
  })
  let studyRevision=0
  q('study').oninput=()=>{studyRevision++;q('study-result').replaceChildren()}
  bind('study-run',async()=>{
    const path=q('study').value.trim(),revision=studyRevision,data=await call('usability-report',{studyPath:path})
    if(revision!==studyRevision)return
    const root=q('study-result');root.replaceChildren()
    const note=document.createElement('p');note.textContent=data.report.measurementType+' · 独立受入は未確認 · '+data.sourceDigest;root.append(note)
    const table=document.createElement('table'),header=document.createElement('tr')
    for(const label of ['課題','条件','割当','完了','正答率','重大誤判断率','根拠確認率']){
      const cell=document.createElement('th');cell.textContent=label;header.append(cell)
    }
    table.append(header)
    const rate=n=>n==null?'未測定':(n*100).toFixed(1)+'%'
    for(const g of data.report.groups){
      const row=document.createElement('tr')
      for(const v of [g.taskId,g.condition,g.assigned,g.completed,rate(g.accuracy),rate(g.critical_rate),rate(g.evidence_check_rate)]){
        const cell=document.createElement('td');cell.textContent=String(v);row.append(cell)
      }
      table.append(row)
    }
    root.append(table)
    if(data.report.findings?.length){
      const heading=document.createElement('h4');heading.textContent='課題別の問題・再試験';root.append(heading)
      for(const finding of data.report.findings){
        const detail=document.createElement('details'),label=document.createElement('summary'),body=document.createElement('pre')
        label.textContent=[finding.taskId,finding.step,finding.id,finding.severity,finding.status].join(' · ')
        body.textContent=[['分類',finding.category],['再現',finding.reproduction],['期待',finding.expected],
          ['実際',finding.actual],['証跡',finding.evidenceRef],['改善案',finding.improvement],
          ['再試験条件',finding.retestCondition],['再試験',finding.retest?JSON.stringify(finding.retest):'未実施']]
          .map(([key,value])=>key+' · '+value).join('\n')
        detail.append(label,body);root.append(detail)
      }
    }
    if(data.report.gaze){
      const heading=document.createElement('h4');heading.textContent='視線集計（校正済み・同意済みのみ）';root.append(heading)
      const gazeTable=document.createElement('table'),head=document.createElement('tr')
      for(const label of ['課題','条件','校正・除外状態','有効時間 ms','欠測 ms','AOI 遷移']){
        const cell=document.createElement('th');cell.textContent=label;head.append(cell)
      }
      gazeTable.append(head)
      for(const g of data.report.gaze){
        const row=document.createElement('tr')
        for(const value of [g.taskId,g.condition,JSON.stringify(g.statuses),g.durationMs,g.missingMs,g.transitions]){
          const cell=document.createElement('td');cell.textContent=String(value);row.append(cell)
        }
        gazeTable.append(row)
      }
      root.append(gazeTable)
      const details=document.createElement('details'),label=document.createElement('summary'),values=document.createElement('pre')
      label.textContent='AOI 別の滞在・再訪・初回注視';values.textContent=JSON.stringify(data.report.gaze.map(g=>({taskId:g.taskId,condition:g.condition,aoi:g.aoi})),null,2)
      details.append(label,values);root.append(details)
    }
    const detail=document.createElement('details'),summary=document.createElement('summary'),body=document.createElement('pre')
    summary.textContent='時間・操作・対応比較の集計'
    body.textContent=JSON.stringify({groups:data.report.groups.map(g=>({taskId:g.taskId,condition:g.condition,
      statuses:g.statuses,completedTimeSeconds:g.completedTimeSeconds,timePartsSeconds:g.timePartsSeconds,
      operationMeasuredAttempts:g.operationMeasuredAttempts,operations:g.operations,criticalKinds:g.critical_kinds})),
      pairedTimeComparison:data.report.pairedTimeComparison,qualityComparison:data.report.qualityComparison,
      interpretation:data.report.interpretation},null,2)
    detail.append(summary,body);root.append(detail);q('status').textContent='利用評価の集計を表示しました'
  })
  bind('switch-preview',async stamp=>{
    const result=await call('switch-preview',{manifestPath:q('manifest').value.trim()})
    if(stamp!==revision)return
    show(result);q('status').textContent='切替計画の確認結果です。設定や作業データは変更していません。'
  })
  bind('preview',async stamp=>{
    const payload={manifestPath:q('manifest').value.trim()}
    prepare('gate',payload,await call('gate-preview',payload),stamp,'save')
  })
  bind('backup-preview',async stamp=>{
    const payload={paths:paths()}
    prepare('backup',payload,await call('backup-preview',payload),stamp,'backup')
  })
  bind('restore-preview',async stamp=>{
    const payload={backupId:q('id').value.trim()}
    prepare('restore',payload,await call('restore-preview',payload),stamp,'restore')
  })
  for(const [name,kind,operation] of [['save','gate','gate-save'],['backup','backup','backup-create'],
    ['restore','restore','restore-stage']]){
    bind(name,async()=>{
      if(prepared?.kind!==kind)throw Error('再度プレビューしてください')
      const {payload,token}=prepared
      invalidate()
      const result=await call(operation,{...payload,previewDigest:token})
      show(result);q('status').textContent='記録しました。原本は変更していません。'
    })
  }
  bind('history',async()=>{
    const data=await call('history')
    q('reports').replaceChildren()
    for(const report of data.reports){
      const option=document.createElement('option')
      option.value=report.id;option.textContent=report.id.slice(0,12)+' · '+report.reason
      q('reports').append(option)
    }
    q('report').disabled=!data.reports.length;show(data);q('status').textContent='記録一覧'
  })
  bind('report',async()=>{show(await call('report',{reportId:q('reports').value}));q('status').textContent='記録を表示しました'})
  q('close').onclick=()=>dialog.close()
  button.onclick=()=>dialog.showModal()
}
