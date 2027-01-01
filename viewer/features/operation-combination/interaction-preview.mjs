import {openInteractionRecordEditor} from './interaction-record-editor.mjs'
import {formatDecisionCsvCell,createDecisionRequestGate} from '../decision-table/decision-preview.mjs'
import {createInteractionEditor} from './interaction-editor.mjs'
import {setupCombinationNavigation,takeCombinationResume} from '../../state/combination-navigation.mjs'
import {searchArtifactPage} from '../../services/artifact-catalog.mjs'
import {basisLines} from './gap-basis.mjs'
import {timingNavigation} from './timing-navigation.mjs'

export function interactionContextMatches(data,snapshot,digest=null){
  return !!data&&!!data.projectId&&data.projectId===snapshot.projectId&&
    data.snapshotId===snapshot.snapshotId&&data.profileId===snapshot.profileId&&
    (!digest||data.previewDigest===digest)
}

// CLI reports are local, untrusted files. Matching a snapshot establishes
// compatibility only; it does not authenticate the report or approve a case.
export function parseCombinationReport(text,snapshotId,profileId){
  const report=JSON.parse(text)?.data
  if(!report||!/^[a-f0-9]{64}$/.test(report.inputDigest||'')||
    !Array.isArray(report.cases)||!Array.isArray(report.duplicateCandidates)||
    !report.catalogErrors||typeof report.catalogErrors!=='object')throw Error('候補検証レポートの形式が無効です。')
  if(report.snapshotId!==snapshotId||report.profileId!==profileId)throw Error('snapshot または profile が異なる旧版のレポートです。')
  const id=v=>typeof v==='string'&&/^[A-Za-z0-9_.:-]{1,200}$/.test(v)
  if(report.cases.some(c=>!c||!id(c.id)||!Array.isArray(c.issues)||c.issues.some(x=>!id(x))||
    c.semanticKey!==null&&!(typeof c.semanticKey==='string'&&/^ICKEY-1:[a-f0-9]{64}$/.test(c.semanticKey)))||
    report.duplicateCandidates.some(g=>!Array.isArray(g)||g.length<2||g.some(x=>!id(x)))||
    Object.entries(report.catalogErrors).some(([k,v])=>!id(k)||!id(v)))throw Error('候補検証レポートの項目が無効です。')
  if(report.tables!==undefined&&(!Array.isArray(report.tables)||report.tables.some(t=>!t||!id(t.id)||
    !Array.isArray(t.issues)||t.issues.some(x=>!id(x))||t.approval!=='not_reviewed'||
    (t.issues.length?t.caseCount!==null:typeof t.caseCount!=='string'||!/^[0-9]{1,128}$/.test(t.caseCount)))))
    throw Error('決定表レポートの項目が無効です。')
  if(report.tablePage!==undefined){
    const p=report.tablePage
    const ordinal=v=>typeof v==='string'&&/^(0|[1-9][0-9]{0,127})$/.test(v)
    if(!p||!id(p.tableId)||!report.tables?.some(t=>t.id===p.tableId&&!t.issues.length)||
      p.candidateOnly!==true||p.status!=='preview'||p.constraintsEvaluated!==false||
      !ordinal(p.total)||!ordinal(p.start)||p.next!==null&&!ordinal(p.next)||
      !Array.isArray(p.rows)||p.rows.length>100||p.rows.some(r=>!r||!id(r.id)||
        !r.selections||typeof r.selections!=='object'||Array.isArray(r.selections)||
        Object.entries(r.selections).some(([k,v])=>!id(k)||!id(v))||
        !Array.isArray(r.cells)||r.cells.some(c=>!c||!id(c.outputId)||
          !['defined','undefined','unknown','needs_review','conflict'].includes(c.specificationState)||
          !Array.isArray(c.expectationCandidates))))
      throw Error('決定表の条件ページが無効です。')
  }
  return report
}
export function expectationValueLabel(value){
  if(value===null||value===undefined)return '(値なし)'
  if(typeof value==='string'&&!value.trim())return '(空文字)'
  return String(value)
}
// Execution state is separate from specification gaps. Only approved verified_by links plus current runs count.
export const executionLabels={not_run:'未実施',stale:'旧版',fail:'FAIL',pass:'PASS',partial:'一部のみ',inconclusive:'判定不能'}
export const specificationLabels={stated:'記載あり',undefined:'未定義候補',basis_unconfirmed:'根拠未確認',conflict:'競合',unknown:'不明'}
export function specificationOptions(){
  return '<option value="all" selected>全て</option>'+Object.entries(specificationLabels)
    .map(([key,label])=>'<option value="'+key+'">'+label+'のみ</option>').join('')
}
export function executionOptions(){
  return '<option value="">全て（実行状態を表示しない）</option><option value="all" selected>全て（実行状態を表示）</option>'+
    ['not_run','stale','fail','pass','partial','inconclusive'].map(k=>'<option value="'+k+'">'+executionLabels[k]+'のみ</option>').join('')
}
// A missing plan is shown apart from specification gaps (不足) and execution results.
export const planLabels={planned:'計画済み',planned_candidate:'計画候補（未承認）',unplanned:'未計画',no_requirement:'要求なし'}
export function caseStatusText(status){
  if(!status)return ''
  const plan=status.plan?' · 計画: '+(planLabels[status.plan]||status.plan):''
  return plan+' · 実行: '+(executionLabels[status.execution]||status.execution)
}
// Collect only links returned for this case's specification anchors.
export function caseEvidenceNavigation(c,data){
  const refs=[...new Set((c.expectations||[]).flatMap(e=>e.sourceAnchorRefs||[]))]
  const sources=[],links=[],patterns=[],runs=[]
  const seen=new Set()
  function add(list,key,value){
    if(!seen.has(key)){seen.add(key);list.push(value)}
  }
  for(const ref of refs){
    if(data.anchors?.[ref])add(sources,'source:'+ref,{ref,anchor:data.anchors[ref]})
    for(const link of data.relatedLinks?.[ref]?.items||[])
      add(links,'link:'+link.requirementId+':'+link.artifact+':'+JSON.stringify(link.span),link)
    for(const link of data.relatedPatterns?.[ref]||[])
      add(patterns,'pattern:'+link.patternId+':'+(link.checkpointId||'')+':'+link.requirementId,link)
    for(const run of data.relatedEvidence?.[ref]||[])
      add(runs,'run:'+run.runId+':'+run.patternId+':'+run.checkpointId+':'+run.requirementId,run)
  }
  return {sources,links,patterns,runs}
}
export function isSelectedRelationPair(pair,left,right,kind){
  return !!pair&&((pair[0]===left&&pair[1]===right)||
    (kind==='same_edge'&&pair[0]===right&&pair[1]===left))
}
export const relationLabels={same_edge:'同 edge',before:'前後',during:'実行中',overlap:'重複',interrupted_by:'中断'}
// Every relation kind stays selectable; kinds without registered pairs are labelled as unregistered.
export function relationOptions(registered){
  return Object.keys(relationLabels).map(value=>{
    const isRegistered=registered.includes(value)
    return {value,label:isRegistered?relationLabels[value]:relationLabels[value]+' · 未登録',registered:isRegistered}
  })
}
export function matrixCellLabel(count){return count?String(count):'未登録'}
// Move within the visible matrix, skipping cells without registered cases.
export function matrixKeyboardDestination(cells,current,key,control=false){
  const enabled=cells.filter(c=>!c.disabled)
  if(!enabled.length)return null
  const here=enabled.find(c=>c.row===current?.row&&c.col===current?.col)
  const ordered=[...enabled].sort((a,b)=>a.row-b.row||a.col-b.col)
  if(key==='Home'||key==='End'){
    const range=control||!here?ordered:ordered.filter(c=>c.row===here.row)
    return key==='Home'?range[0]:range.at(-1)
  }
  if(!here)return null
  const direction={ArrowLeft:[0,-1],ArrowRight:[0,1],ArrowUp:[-1,0],ArrowDown:[1,0]}[key]
  if(!direction)return null
  const [dr,dc]=direction
  return enabled.filter(c=>dr?c.col===here.col&&(c.row-here.row)*dr>0:
    c.row===here.row&&(c.col-here.col)*dc>0)
    .sort((a,b)=>Math.abs(a.row-here.row)+Math.abs(a.col-here.col)-Math.abs(b.row-here.row)-Math.abs(b.col-here.col))[0]||null
}
export function cellBreakdownLabel(b){
  return '未定義 '+b.undefined+' · 根拠未確認 '+b.basisUnconfirmed+' · 競合 '+b.conflict+' · 未割当 '+b.unassigned
}
export const opcLabels={'OPC-01':'同時成立の規約','OPC-03':'実行中の重複','OPC-04':'完了・中断の境界',
  'OPC-05':'同一/異資源の条件','OPC-06':'複数transactionの順序','OPC-07':'介入時の副作用','OPC-09':'根拠ありだが検証未割当'}
export function opcDiagnosticLines(findings,notDerived){
  const lines=findings.map(f=>f.code+' · '+(opcLabels[f.code]||f.code)+' · 段階 '+(f.phaseIds?.join(', ')||'—')+
    ' · 動作 '+(f.occurrenceIds?.join(', ')||'—')+' · 観測点 '+(f.stepRef??'—')+
    (f.expectationIds?.length?' · 期待 '+f.expectationIds.join(', '):'')+' · 候補（未承認）')
  lines.push('未導出: '+notDerived.join(', ')+'（仕様規則が未定義のため候補を作りません）')
  return lines
}
function interactionExportRow(c,includeStatus){
  return {id:c.id,title:c.title,specificationGaps:c.gaps||[],
    ...(includeStatus?{status:c.status??null}:{})}
}
function interactionCsvRow(row,includeStatus){
  const status=row.status||{},state=value=>typeof value==='string'?value:value?.state??''
  return [row.id,row.title,row.specificationGaps.join(' '),
    ...(includeStatus?[state(status.specification),(status.specificationGroups||[]).join(' '),state(status.plan),state(status.execution),
      (status.plan?.requirementIds||[]).join(' '),(status.plan?.patternIds||[]).join(' '),
      (status.plan?.candidatePatternIds||[]).join(' '),(status.execution?.stalePatternIds||[]).join(' ')]:[])]
    .map(formatDecisionCsvCell).join(',')
}
export function crossDomainMarker(c){return c.crossDomain?' · 別domain・時刻未展開':''}
// Export the same population as the current pair or multi-operation list.
export function interactionExportScope({pair,kind,multiOps=null}){
  if(multiOps!==null)return {params:{multi:'1',...(multiOps.length?{ops:multiOps.join(',')}:{})},label:'3動作以上'}
  if(pair)return {params:{left:pair[0],right:pair[1],relation:kind},label:pair[0]+' / '+pair[1]+' · '+(relationLabels[kind]||kind)}
  return {params:{},label:'全動作の候補'}
}
export function interactionExport(cases,kind,gapsOnly,truncated=false,includeStatus=false,scope=null){
  const rows=cases.map(c=>interactionExportRow(c,includeStatus))
  if(kind==='json')return JSON.stringify({gapsOnly,verified:false,truncated,...(scope?{scope}:{}),count:rows.length,cases:rows},null,2)+'\n'
  const lines=[['case_id','title','specification_gaps',...(includeStatus?['specification_state','specification_groups','plan_state','execution_state',
    'requirement_ids','pattern_ids','candidate_pattern_ids','stale_pattern_ids']:[])].map(formatDecisionCsvCell).join(',')]
  for(const r of rows)lines.push(interactionCsvRow(r,includeStatus))
  if(truncated)lines.push(['(truncated)','出力は上限で打ち切られています','',...(includeStatus?Array(8).fill(''):[])].map(formatDecisionCsvCell).join(','))
  return lines.join('\r\n')+'\r\n'
}

// Stream immutable, filtered pages without retaining the complete result.
export async function streamInteractionExport(fetchPage,write,kind,gapsOnly,signal,progress=()=>{},includeStatus=false,scope=null){
  const check=()=>{if(signal.aborted)throw Error('出力を中止しました。')}
  let cursor=0,total=null,count=0
  check()
  await write(kind==='json'?' {"gapsOnly":'+JSON.stringify(gapsOnly)+',"verified":false,"truncated":false,'+
    (scope?'"scope":'+JSON.stringify(scope)+',':'')+'"cases":[':
    interactionExport([], 'csv', gapsOnly,false,includeStatus))
  while(true){
    check()
    const page=await fetchPage(cursor,100,gapsOnly)
    check()
    if(!Number.isSafeInteger(page.total)||page.total<cursor||total!==null&&page.total!==total||
      !Array.isArray(page.cases)||page.cases.length!==Math.min(100,page.total-cursor))throw Error('出力ページが無効です。')
    total=page.total
    const end=cursor+page.cases.length
    if(page.next!==(end<total?end:null))throw Error('出力ページの位置が無効です。')
    let chunk=''
    for(const item of page.cases){
      const row=interactionExportRow(item,includeStatus)
      if(kind==='json')chunk+=(count?',':'')+JSON.stringify(row)
      else chunk+=interactionCsvRow(row,includeStatus)+'\r\n'
      count++
    }
    if(chunk)await write(chunk)
    check();cursor=end;progress({count,total})
    if(page.next===null)break
  }
  if(kind==='json')await write('],"count":'+count+'}\n')
  check()
  return {count,total}
}
function occurrenceResourceLabels(occurrence){
  return [...new Set([...(occurrence.resourceLabels||[]),...(occurrence.resourceLabel==null?[]:[occurrence.resourceLabel])])]
}
// Each value belongs to a specific edge and phase. Empty cells stay empty.
export function timelineGrid(interaction){
  // Edge numbers are comparable only inside one clock domain.
  const domains=[...new Set(interaction.steps.map(s=>s.domainRef||'未指定'))]
  const domainOrder=new Map(domains.map((domain,i)=>[domain,i]))
  const domainOf=step=>step.domainRef||'未指定'
  const steps=[...interaction.steps].sort((a,b)=>domainOrder.get(domainOf(a))-domainOrder.get(domainOf(b))||a.edge-b.edge)
  const columns=['input','pre','sample','post']
  const positions=new Map(steps.map((step,i)=>[step.id,i])),rows=new Map()
  function put(kind,label,step,phase,value){
    const index=positions.get(step),column=columns.indexOf(phase)
    if(index===undefined||column<0)return
    const domain=domainOf(steps[index]), key=JSON.stringify([kind,label,domain])
    if(!rows.has(key))rows.set(key,{kind,label,domain,cells:new Map()})
    const cells=rows.get(key).cells,position=index*4+column
    if(!cells.has(position))cells.set(position,[])
    cells.get(position).push(value)
  }
  for(const step of steps){
    if(step.stimulusEvents){
      for(const event of step.stimulusEvents)
        put('input',event.observable,step.id,event.phase,{value:event.value})
    }else for(const [signal,value] of Object.entries(step.stimuli||{}))
      put('input',signal,step.id,'input',{value})
  }
  const unplacedOccurrences=[]
  for(const occurrence of interaction.occurrences||[]){
    const phase=Object.hasOwn(occurrence,'samplingPhase')?occurrence.samplingPhase:'sample'
    if(!columns.includes(phase)){unplacedOccurrences.push(occurrence);continue}
    put('operation','動作',occurrence.stepRef,phase,{value:[occurrence.operationId,occurrence.phaseId,occurrence.transactionLabel??occurrence.transactionRef,...occurrenceResourceLabels(occurrence)].filter(Boolean).join(' · ')})
  }
  for(const expectation of interaction.expectations||[])
    put('expectation',expectation.observable,expectation.stepRef,expectation.phase,{value:expectation.value,expectation})
  const gaps=new Map(), boundaries=new Map()
  for(let i=1;i<steps.length;i++){
    const previous=steps[i-1],current=steps[i]
    if(domainOf(previous)!==domainOf(current))boundaries.set(i,{from:domainOf(previous),to:domainOf(current)})
    if(previous.domainRef===current.domainRef&&current.edge>previous.edge+1)
      gaps.set(i,{first:previous.edge+1,last:current.edge-1})
  }
  return {steps,columns,gaps,boundaries,domains,unplacedOccurrences,rows:[...rows.values()]}
}

// Only literal binary samples become wave lanes. Missing or conflicting
// samples remain gaps, and input and observation phases never share a lane.
export function timelineWaves(grid,rows=grid.rows){
  const lanes=[]
  for(const row of rows){
    if(row.kind==='operation')continue
    const phases=new Map()
    for(const [position,items] of row.cells){
      if(items.length!==1||!['0','1',0,1].includes(items[0].value))continue
      const phase=grid.columns[position%4],index=Math.floor(position/4)
      if(!phases.has(phase))phases.set(phase,[])
      phases.get(phase).push({index,edge:grid.steps[index].edge,level:Number(items[0].value),
        expectation:items[0].expectation})
    }
    for(const [phase,points] of phases){
      points.sort((a,b)=>a.index-b.index)
      lanes.push({kind:row.kind,label:row.label,domain:row.domain,phase,points})
    }
  }
  return lanes
}

// Request, accept, abort and release are separate markers; each transaction key stays its own row.
export const lifecycleMarkerLabels={request:'受付前 (request)',accept:'受付済み (accept)',abort:'キャンセル (abort)',release:'解放 (release)'}
export function lifecycleRows(lifecycle){
  const kinds=Object.keys(lifecycleMarkerLabels)
  return (lifecycle?.transactions||[]).map(t=>({
    key:t.transactionKey.map(v=>v===null?'(未受付)':String(v)).join(' / '),
    state:t.state,
    markers:(t.markers||[]).filter(m=>kinds.includes(m.kind)).map(m=>({
      eventId:m.eventId,kind:m.kind,label:lifecycleMarkerLabels[m.kind],
      order:m.orderKnown?m.order:null})),
    findings:(t.findings||[]).map(f=>f.obligationRef+' · '+f.status)}))
}
export function lifecycleSection(lifecycle){
  const rows=lifecycleRows(lifecycle)
  if(!rows.length)return null
  const box=document.createElement('section')
  box.setAttribute('aria-label','Transaction ライフサイクル')
  const head=document.createElement('h3');head.textContent='Transaction ライフサイクル（候補・未検証）';box.append(head)
  for(const row of rows){
    const p=document.createElement('p');p.dataset.transaction=row.key
    p.append(row.key+' · '+row.state+' ')
    for(const m of row.markers){
      const b=document.createElement('span');b.dataset.marker=m.kind;b.dataset.event=m.eventId
      b.textContent='['+m.label+(m.order===null?' · 順序不明':' · #'+m.order)+']';p.append(b,' ')
    }
    if(row.findings.length)p.append('· '+row.findings.join(', '))
    box.append(p)
  }
  return box
}

const findingNames={missing_value:'期待値未記載',missing_basis:'仕様根拠未記載',
  unresolved_basis:'仕様根拠を解決できません',conflicting_literals:'同一時点の整数期待値が競合',
  discontinuous_literals:'連続edgeのpostと次のpreが不一致です。入力変化や非同期動作を確認してください。'}
const linkReviewLabel=state=>({approved:'承認済み',proposed:'候補',reviewed:'レビュー済み'}[state]||state||'未確認')
export function expectationFindings(findings,id){
  return (findings||[]).filter(f=>f.expectationIds.includes(id)).map(f=>findingNames[f.code]||f.code)
}
export function canRestoreGapReview(saved,id,snapshot,revision,digest){
  return !!saved&&saved.id===id&&saved.snapshot===snapshot&&saved.revision===revision&&saved.digest===digest
}
export function gapFocusIndex(key,index,count){
  if(index<0||index>=count)return null
  if(key==='Home')return 0
  if(key==='End')return count-1
  if(key==='ArrowDown'||key==='ArrowRight')return Math.min(count-1,index+1)
  if(key==='ArrowUp'||key==='ArrowLeft')return Math.max(0,index-1)
  return null
}
function gapArrowNavigation(root,selector){
  root.addEventListener('keydown',event=>{
    if(event.isComposing||event.keyCode===229||event.altKey||event.ctrlKey||event.metaKey||event.shiftKey)return
    const items=[...root.querySelectorAll(selector)]
    const index=gapFocusIndex(event.key,items.indexOf(event.target),items.length)
    if(index===null)return
    event.preventDefault()
    items[index].focus()
  })
}
export function interactionFindingView(findings,expectations,inspect){
  if(!findings?.length)return null
  const box=document.createElement('details'), summary=document.createElement('summary')
  summary.textContent='表示範囲の診断候補 · '+findings.length+' 件';box.append(summary)
  const byId=new Map(expectations.map(e=>[e.id,e]))
  for(const finding of findings){
    const row=document.createElement('p');row.textContent=findingNames[finding.code]||finding.code
    for(const key of finding.expectationIds){
      const observation=byId.get(key)
      if(!observation)continue
      const button=document.createElement('button');button.textContent=key+' · 根拠'
      button.onclick=()=>inspect(observation);row.append(' ',button)
    }
    box.append(row)
  }
  return box
}

export function setupInteractionPreview(button,{request,snapshot,artifactCatalog,openPattern=()=>false,openPatternFromCase=()=>false}){
  const dialog=document.createElement('dialog')
  dialog.className='interaction-preview'
  dialog.setAttribute('aria-label','動作組合せ候補')
  dialog.innerHTML=`<header><strong>動作組合せ候補</strong><button data-close>閉じる</button></header>
    <p>手動候補の期待です。実測結果や承認を表しません。</p>
    <div data-kind-tabs role="group" aria-label="時間関係"></div>
    <label><input type="checkbox" data-gaps> 仕様不足のある候補のみ</label>
    <label>仕様状態 <select data-specification>${specificationOptions()}</select></label>
    <label>実行状態 <select data-execution>${executionOptions()}</select></label>
    <span data-export-scope></span><button data-export-csv>CSV 出力</button><button data-export-json>JSON 出力</button>
    <button data-export-cancel hidden>出力を中止</button>
    <label><input type="checkbox" data-draft-view> 保存候補を表示</label><p role="status"></p>
    <details><summary>修正案の一括レビュー</summary><section data-bundle-items></section>
      <button data-bundle-export disabled>レビュー束を出力</button><p data-bundle-status role="status"></p></details>
    <details><summary>構造化候補の検証レポート</summary>
      <label>CLI レポートを開く（端末内） <input type="file" accept=".json,application/json" data-report-file></label>
      <section data-report aria-label="候補検証レポート"></section></details>
    <nav><button data-up>行の前へ</button><button data-down>行の次へ</button>
      <button data-left>列の前へ</button><button data-right>列の次へ</button></nav>
    <details><summary>3動作以上の組合せ</summary>
      <label>動作 ID（すべて含む、最大8件） <input data-multi-ops placeholder="READ,WRITE"></label>
      <button data-multi-search>候補を表示</button></details>
    <section data-gaplist aria-label="仕様不足の候補"></section>
    <div data-matrix class="decision-scroll"></div><section data-cases></section>
    <section data-timeline></section><section data-detail></section>`
  document.body.append(dialog)
  setupCombinationNavigation(dialog,'interaction',snapshot)
  const el=key=>dialog.querySelector('[data-'+key+']')
  const status=dialog.querySelector('[role=status]'), size=12
  let reportTicket=0
  const reportArea=el('report'), reportFile=el('report-file')
  function showReport(report,page=0){
    reportArea.replaceChildren()
    const add=(tag,text)=>{const n=document.createElement(tag);n.textContent=text;reportArea.append(n);return n}
    add('p','ローカルレポート · 版一致 · 承認状態は未確認 · 入力 '+report.inputDigest)
    add('p','カタログ診断 '+Object.keys(report.catalogErrors).length+' 件 · 重複候補 '+report.duplicateCandidates.length+' 組')
    if(report.tablePage){
      const p=report.tablePage, details=add('details','')
      const summary=document.createElement('summary')
      summary.textContent=p.tableId+' · 条件 '+p.start+' から / '+p.total+' · 候補のみ'
      details.append(summary)
      const body=document.createElement('section');details.append(body)
      const draw=(offset)=>{
        body.replaceChildren()
        for(const row of p.rows.slice(offset,offset+10)){
          const item=document.createElement('p')
          item.textContent=Object.entries(row.selections).map(([k,v])=>k+'='+v).join(' · ')+' · '+
            row.cells.map(c=>c.outputId+' '+c.specificationState+' '+JSON.stringify(c.expectationCandidates).slice(0,500)).join(' | ')
          body.append(item)
        }
        for(const [label,target] of [['前へ',offset-10],['次へ',offset+10]]){
          const b=document.createElement('button');b.textContent=label
          b.disabled=target<0||target>=p.rows.length;b.onclick=()=>draw(target);body.append(b)
        }
        const note=document.createElement('small')
        note.textContent='未承認候補 · 制約・実行結果は未評価 · 次の範囲は CLI で取得';body.append(note)
      }
      details.ontoggle=()=>{if(details.open&&!body.childElementCount)draw(0)}
    }
    const rows=[...Object.entries(report.catalogErrors).map(([id,issue])=>id+' · '+issue),
      ...report.duplicateCandidates.map(ids=>'重複候補 · '+ids.join(', ')),
      ...(report.tables||[]).map(t=>t.id+' · 決定表 · '+(t.issues.length?t.issues.join(', '):
        t.caseCount+' 条件 · 未承認')),
      ...report.cases.map(c=>c.id+' · '+(c.issues.length?c.issues.join(', '):c.semanticKey||'手動確認'))]
    const perPage=40, pages=Math.max(1,Math.ceil(rows.length/perPage))
    rows.slice(page*perPage,(page+1)*perPage).forEach(row=>add('p',row))
    const nav=add('nav','')
    for(const [label,target] of [['前へ',page-1],['次へ',page+1]]){
      const b=document.createElement('button');b.textContent=label;b.disabled=target<0||target>=pages
      b.onclick=()=>showReport(report,target);nav.append(b)
    }
    nav.append(' '+(page+1)+' / '+pages)
  }
  reportFile.onchange=async()=>{
    const file=reportFile.files[0], ticket=++reportTicket
    reportArea.replaceChildren()
    if(!file)return
    try{
      if(file.size>4*1024*1024)throw Error('レポートがサイズ上限を超えています。')
      const report=parseCombinationReport(await file.text(),snapshot.snapshotId,snapshot.profileId)
      if(ticket===reportTicket)showReport(report)
    }catch(error){if(ticket===reportTicket)reportArea.textContent=error.message}
    finally{if(ticket===reportTicket)reportFile.value=''}
  }
  let controller=null, gapController=null, row=0, col=0, kind='same_edge', digest=null, evidenceContext=null, sourceKind='candidate', gapsOnly=false, selectedPair=null, gapPos={group:null,start:0,id:null,resume:false,view:null,code:'',q:'',state:'all',assignee:''}
  let returnToGap=null, returnToCase=null, caseResume=null, restoreExcerpts=new Set(), restoreSourceFocus=null
  let reviewCapture=null, reviewResume=null
  let draftRevision=null, exportController=null, recordMode=false
  const recordSource=kind=>kind==='canonical'||kind==='record-draft'
  function requestInteractionPage(query,options){
    return request((recordMode&&query.has('draft')?'/api/v1/interaction-record-preview?':
      '/api/v1/interaction-preview?')+query,options)
  }
  const editor=document.createElement('dialog')
  editor.className='interaction-preview'
  editor.setAttribute('aria-label','動作組合せ候補の編集')
  editor.innerHTML='<header><strong>動作組合せ候補を編集</strong><button data-close>閉じる</button></header>'+
    '<p>ステップ・動作・時間関係・期待の候補です。元の仕様は変更しません。</p>'+
    '<section data-case-form></section><label hidden>ケース JSON<textarea data-case rows="20" style="width:100%;font-family:monospace"></textarea></label>'+
    '<label>変更理由 <input data-reason maxlength="2000"></label>'+
    '<button data-rebase hidden>現行版を基準に再確認</button><button data-save>候補を保存</button><p role="status"></p>'
  document.body.append(editor)
  const editField=editor.querySelector('[data-case]'), editStatus=editor.querySelector('[role=status]')
  const candidateEditor=createInteractionEditor(editor.querySelector('[data-case-form]'),editField)
  const editSave=editor.querySelector('[data-save]'), editRebase=editor.querySelector('[data-rebase]')
  let editContext=null, editId=null, rebasing=false
  const editRequest=createDecisionRequestGate(), draftRequest=createDecisionRequestGate()
  editor.querySelector('[data-close]').onclick=()=>editor.close()
  editor.addEventListener('close',()=>{editRequest.cancel();editContext=null;editSave.disabled=true})
  async function editCase(id){
    if(recordMode){
      openInteractionRecordEditor({id,snapshot,request,onSaved:saved=>{
        draftRequest.cancel();draftRevision=saved.revision;el('draft-view').checked=true
        el('gaplist').hidden=true;digest=null;selectedPair=null;row=col=0;matrix()
      }})
      return
    }
    const signal=editRequest.begin()
    editContext=null;editId=id;rebasing=false;editSave.disabled=true;editRebase.hidden=true
    editField.value='';editor.querySelector('[data-reason]').value=''
    editStatus.textContent='読み込み中…';editor.showModal()
    try{
      const response=await request('/api/v1/interaction-draft?'+new URLSearchParams({snapshot:snapshot.snapshotId}),{
        signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('候補を取得できません。')
      const context=await response.json()
      if(!editRequest.isCurrent(signal)||!editor.open)return
      editContext=context
      const candidate=editContext.table.cases.find(c=>c.id===id)
      if(!candidate)throw Error('このケースは保存候補にありません。')
      candidateEditor.load(candidate,editContext.table.operations)
      editStatus.textContent=editContext.stale?'元の版が変わっています。':'候補版 '+editContext.revision
      editSave.disabled=!!editContext.stale;editRebase.hidden=!editContext.stale
    }catch(error){if(editRequest.isCurrent(signal))editStatus.textContent=error.message}
  }
  editRebase.onclick=()=>{
    if(!editContext?.stale)return
    editContext.baseDigest=editContext.currentBaseDigest;rebasing=true
    editRebase.hidden=true;editSave.disabled=false
    editStatus.textContent='現行の仕様と候補を照合して保存してください。'
  }
  editSave.onclick=async()=>{
    if(!editContext)return
    const signal=editRequest.begin()
    editSave.disabled=true
    try{
      const candidate=candidateEditor.read(), reason=editor.querySelector('[data-reason]').value
      if(candidate.id!==editId||!reason.trim())throw Error('ケースIDを保持し、変更理由を入力してください。')
      const table=structuredClone(editContext.table), index=table.cases.findIndex(c=>c.id===editId)
      if(index<0)throw Error('ケースがありません。')
      table.cases[index]=candidate
      const response=await request('/api/v1/interaction-draft',{method:'POST',signal,headers:{
        'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshotId:snapshot.snapshotId,baseDigest:editContext.baseDigest,
          revision:editContext.revision,table,reason,rebase:rebasing})})
      if(!response.ok)throw Error(response.status===409?'版が変わりました。開き直してください。':'時間関係と参照を確認してください。')
      const saved=await response.json()
      if(!editRequest.isCurrent(signal)||!editor.open)return
      draftRequest.cancel()
      draftRevision=saved.revision;el('draft-view').checked=true;el('gaplist').hidden=true
      digest=null;selectedPair=null;row=col=0;editor.close();matrix()
    }catch(error){if(editRequest.isCurrent(signal))editStatus.textContent=error.message}
    finally{if(editRequest.isCurrent(signal))editSave.disabled=false}
  }
  function node(tag,text){const n=document.createElement(tag);n.textContent=text;return n}
  function action(text,fn){const b=node('button',text);b.onclick=fn;return b}
  const bundle=new Map()
  let bundleBusy=false
  function renderBundle(){
    const area=el('bundle-items');area.replaceChildren()
    for(const entry of bundle.values()){
      const row=node('p',entry.draftId+' · r'+entry.revision+' · '+entry.caseId+' / '+entry.expectationId+' ')
      row.append(action('除外',()=>{bundle.delete(entry.draftId);renderBundle()}));area.append(row)
    }
    el('bundle-export').disabled=bundleBusy||!bundle.size
  }
  el('bundle-export').onclick=async()=>{
    if(bundleBusy||!bundle.size)return
    bundleBusy=true;renderBundle();const message=el('bundle-status');message.textContent='出力中…'
    try{
      const res=await request('/api/v1/gap-draft-bundle',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify({snapshotId:snapshot.snapshotId,
        profileId:snapshot.profileId,entries:[...bundle.values()]})})
      if(!res.ok)throw Error(res.status===409?'版の変更または原文範囲の重複があります。':'レビュー束を出力できません。')
      const packet=await res.json(),url=URL.createObjectURL(new Blob([JSON.stringify(packet,null,2)+'\n'],{type:'application/json'}))
      const link=document.createElement('a');link.href=url;link.download='gap-review-bundle.json';link.click()
      setTimeout(()=>URL.revokeObjectURL(url),1000);message.textContent='レビュー束を出力しました。原文は未変更です。'
    }catch(error){message.textContent=error.message}
    finally{bundleBusy=false;renderBundle()}
  }
  const executionQuery=()=>({...((el('execution').value)?{execution:el('execution').value}:{}),
    specification:el('specification').value||'all'})
  function begin(){controller?.abort();controller=new AbortController();return controller.signal}
  async function get(params,signal){
    const query=new URLSearchParams({snapshot:snapshot.snapshotId,...params})
    if(el('draft-view').checked&&draftRevision)query.set('draft',String(draftRevision))
    const res=await requestInteractionPage(query,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
    if(!res.ok)throw Error('動作組合せを取得できません。')
    const data=await res.json()
    if(signal.aborted)throw Error('cancelled')
    if(!interactionContextMatches(data,snapshot,digest))
      throw Error('候補の版が変わりました。閉じて開き直してください。')
    digest=data.previewDigest
    sourceKind=data.sourceKind||'candidate'
    if(recordSource(sourceKind))recordMode=true
    el('draft-view').disabled=false
    evidenceContext={projectId:data.projectId,snapshotId:data.snapshotId,profileId:data.profileId}
    return data
  }
  function fail(error,signal){if(!signal.aborted)status.textContent=error.message}
  async function matrix(){
    const signal=begin()
    el('cases').replaceChildren();el('timeline').replaceChildren();el('detail').replaceChildren()
    el('matrix').replaceChildren();status.textContent='読み込み中…'
    try{
      const data=await get({row:String(row),col:String(col),size:String(size),relation:kind,
        ...(gapsOnly?{gaps:'1'}:{}),...executionQuery()},signal)
      multiMode=false
      el('kind-tabs').replaceChildren(...relationOptions(data.relationKinds).map(({value,label,registered})=>{
        const tab=action(label,()=>{kind=value;matrix()})
        tab.setAttribute('aria-pressed',String(kind===value));tab.dataset.kind=value
        if(!registered)tab.title='手動登録はありません（0 件）'
        return tab
      }),multiKindTab())
      status.textContent=data.title+' · 操作 '+data.total+' 件 · '+(row+1)+'行 / '+(col+1)+'列'+
        (data.relationKinds.includes(kind)?'':' · 「'+relationLabels[kind]+'」の手動登録はありません（0 件）')
      el('up').disabled=row===0;el('left').disabled=col===0
      el('down').disabled=row+size>=data.total;el('right').disabled=col+size>=data.total
      const counts=new Map(data.cells.map(c=>[c.left+'|'+c.right,c.count])), directed=data.cells.some(c=>c.directed)
      const breakdowns=new Map(data.cells.map(c=>[c.left+'|'+c.right,c.breakdown]))
      const table=node('table',''), head=node('tr',''), keyboardCells=[];head.append(node('th','A / B'))
      table.setAttribute('aria-label','動作組合せ。矢印キーで登録セル間を移動できます。')
      for(const right of data.columns)head.append(node('th',right))
      table.append(head)
      for(const [rowIndex,left] of data.rows.entries()){
        const tr=node('tr','');tr.append(node('th',left))
        for(const [colIndex,right] of data.columns.entries()){
          const td=node('td',''), count=counts.get(left+'|'+right)||0
          td.append(action(matrixCellLabel(count),()=>{selectedPair=[left,right];cases(left,right,0)}))
          td.firstChild.dataset.left=left;td.firstChild.dataset.right=right
          const breakdown=breakdowns.get(left+'|'+right)
          td.firstChild.setAttribute('aria-label',(directed?left+' → '+right:left+' / '+right)+(left===right?' · 対角(同一動作の別発生)':'')+' · '+
            (count?count+' 件 · '+cellBreakdownLabel(breakdown):'未登録'))
          if(breakdown)td.append(node('small',cellBreakdownLabel(breakdown)))
          if(left===right)td.firstChild.dataset.diagonal='1'
          if(directed)td.firstChild.title=left+' → '+right
          td.firstChild.setAttribute('aria-pressed',String(isSelectedRelationPair(selectedPair,left,right,kind)))
          td.firstChild.disabled=!count;tr.append(td)
          keyboardCells.push({row:rowIndex,col:colIndex,el:td.firstChild,disabled:!count})
        }
        table.append(tr)
      }
      let focusCell=keyboardCells.find(c=>!c.disabled&&isSelectedRelationPair(selectedPair,
        data.rows[c.row],data.columns[c.col],kind))||keyboardCells.find(c=>!c.disabled)
      for(const cell of keyboardCells)cell.el.tabIndex=cell===focusCell?0:-1
      table.onfocusin=event=>{
        const cell=keyboardCells.find(c=>c.el===event.target)
        if(cell&&!cell.disabled&&cell!==focusCell){if(focusCell)focusCell.el.tabIndex=-1;focusCell=cell;cell.el.tabIndex=0}
      }
      table.onkeydown=event=>{
        if(event.defaultPrevented||event.isComposing||event.altKey||event.metaKey||event.shiftKey)return
        const current=keyboardCells.find(c=>c.el===event.target)
        const next=matrixKeyboardDestination(keyboardCells,current,event.key,event.ctrlKey)
        if(next){event.preventDefault();next.el.focus()}
      }
      el('matrix').append(table)
      if(selectedPair&&!data.cells.some(c=>isSelectedRelationPair(selectedPair,c.left,c.right,kind)))selectedPair=null
      showExportScope()
      if(selectedPair)return cases(...selectedPair,0)
    }catch(error){fail(error,signal)}
  }
  let caseList=null
  function rememberCases(data,query,start){
    caseList={ids:data.cases.map(c=>c.id),query,start,next:data.next,total:data.total}
  }
  async function adjacentCase(id,direction){
    const list=caseList,index=list?.ids.indexOf(id)
    if(!list||index<0)return
    const saved=caseResume?.capture?.()||{}
    const adjacent=list.ids[index+direction]
    if(adjacent){await detail(adjacent,0,null,saved);return}
    const start=direction>0?list.next:list.start>0?Math.max(0,list.start-20):null
    if(start==null)return
    const signal=begin()
    try{
      const data=await get({...list.query,start:String(start),size:'20'},signal)
      if(signal.aborted||caseList!==list||!data.cases.length)return
      rememberCases(data,list.query,start)
      await detail(direction>0?data.cases[0].id:data.cases.at(-1).id,0,null,saved)
    }catch(error){fail(error,signal)}
  }
  async function cases(left,right,start){
    showExportScope()
    const signal=begin()
    for(const cell of el('matrix').querySelectorAll('button[data-left]'))
      cell.setAttribute('aria-pressed',String(isSelectedRelationPair([left,right],cell.dataset.left,cell.dataset.right,kind)))
    el('cases').replaceChildren();el('timeline').replaceChildren();el('detail').replaceChildren()
    try{
      const query={left,right,relation:kind,...(gapsOnly?{gaps:'1'}:{}),...executionQuery()}
      const data=await get({...query,start:String(start),size:'20'},signal)
      rememberCases(data,query,start)
      const list=el('cases');list.append(node('h3',left+' / '+right+' · '+data.total+' 件'))
      for(const c of data.cases){
        list.append(action(c.id+' · '+c.title+crossDomainMarker(c)+(c.pairs&&c.pairs.length?' · '+c.pairs.map(p=>p.id.slice(p.id.indexOf(':')+1)).join(', '):'')+(c.gaps&&c.gaps.length?' · 不足: '+c.gaps.join(', '):'')+caseStatusText(c.status),()=>detail(c.id)))
        for(const pair of c.pairs||[]){
          const group=node('details','')
          group.append(node('summary',pair.id+' · '+(pair.members||[]).length+' 関係'))
          for(const member of pair.members||[]){
            const line=node('p','')
            for(const [occ,index] of [[member.fromOccurrence,member.fromStepIndex],[member.toOccurrence,member.toStepIndex]]){
              if(!occ)continue
              line.append(action([occ.id,occ.operationId,occ.phaseId,occ.stepRef,occ.resourceLabel].filter(Boolean).join(' · '),
                ()=>detail(c.id,Number.isInteger(index)?Math.floor(index/50)*50:0,occ.stepRef)))
            }
            group.append(line)
          }
          list.append(group)
        }
      }
      if(start)list.append(action('前の候補',()=>cases(left,right,Math.max(0,start-20))))
      if(data.next!==null)list.append(action('次の候補',()=>cases(left,right,data.next)))
    }catch(error){fail(error,signal)}
  }
  let multiMode=false, multiSelection=[]
  function showExportScope(){
    el('export-scope').textContent='出力範囲 · '+interactionExportScope({pair:selectedPair,kind,
      multiOps:multiMode?multiSelection:null}).label
  }
  async function multiCases(ops,start=0){
    const signal=begin()
    selectedPair=null;multiMode=true;multiSelection=[...ops]
    showExportScope()
    el('cases').replaceChildren();el('timeline').replaceChildren();el('detail').replaceChildren()
    try{
      const query={multi:'1',...(ops.length?{ops:ops.join(',')}:{}),
        ...(gapsOnly?{gaps:'1'}:{}),...executionQuery()}
      const data=await get({...query,start:String(start),size:'20'},signal)
      rememberCases(data,query,start)
      const list=el('cases')
      list.append(node('h3','3動作以上 · '+data.total+' 件'))
      if(data.coverage)list.append(node('p','手動登録 '+data.coverage.explored+' 件のみ。未登録の高次組合せは未展開で、探索上限は設定されていません（漏れなしの意味ではありません）。'))
      const scope=data.coverage?.catalogSkeletonScope
      if(scope){
        const labels={simultaneous_pair:'同時ペア',ordered_pair:'順序付きペア',simultaneous_triple:'同時3動作',
          ordered_triple:'順序付き3動作',simultaneous_quad:'同時4動作',arity_five_or_more:'5動作以上'}
        const describe=items=>items.map(item=>(labels[item.kind]||item.kind)+' '+(item.count??'未算定')).join(' / ')
        list.append(node('p','全カタログ '+scope.operations+' 動作 · 骨格数 '+describe(scope.enumerated)))
        list.append(node('p','対象外の骨格 '+describe(scope.notEnumerated)+'。位相・資源・時刻の展開や検証実績を示す件数ではありません。'))
      }
      for(const c of data.cases)list.append(action(c.id+' · '+c.title+' · '+c.occurrenceCount+
        ' 動作 · '+c.operations.join(', ')+(c.gaps.length?' · 不足: '+c.gaps.join(', '):'')+caseStatusText(c.status),()=>detail(c.id)))
      if(start)list.append(action('前の候補',()=>multiCases(ops,Math.max(0,start-20))))
      if(data.next!==null)list.append(action('次の候補',()=>multiCases(ops,data.next)))
    }catch(error){fail(error,signal)}
  }
  function multiOperations(){
    const ops=[...new Set(el('multi-ops').value.trim().split(/[\s,]+/).filter(Boolean))]
    if(ops.length>8||ops.some(op=>!/^[A-Z][A-Z0-9_-]{0,127}$/.test(op))){
      status.textContent='動作 ID を8件以内で指定してください。';return null
    }
    return ops
  }
  function multiKindTab(){
    const tab=action('3動作以上',()=>{const ops=multiOperations();if(ops)multiCases(ops)})
    tab.setAttribute('aria-pressed',String(multiMode));tab.dataset.kind='multi'
    return tab
  }
  el('multi-search').onclick=()=>{const ops=multiOperations();if(ops)multiCases(ops)}
  const groupLabels={undefined:'未定義候補',unknown:'期待値不明',spec_missing:'仕様欠落の記録',basis_unconfirmed:'根拠未確認',conflict:'競合',other:'その他'}
  // Read a bounded excerpt only on demand; the full anchor remains navigable.
  function sourceExcerpt(parent,id,anchor,signal){
    const file=artifactCatalog.get(anchor.artifact)
    if(!file?.hash||(anchor.hash&&anchor.hash!==file.hash)){parent.append(node('span',id+' · 原文の版を取得できません'));return}
    const sourceHash=anchor.hash||file.hash
    const details=node('details',''), summary=node('summary',id+' · 原文を表示'), pre=node('pre','')
    details.dataset.sourceAnchor=id
    pre.style.cssText='white-space:pre-wrap;max-height:180px;overflow:auto'
    details.append(summary,pre,action('原文へ移動',()=>jump(anchor.artifact,anchor.span,[],sourceHash,id)))
    let loaded=false, loading=false
    details.ontoggle=async()=>{
      if(!details.open||loaded||loading||signal.aborted)return
      loading=true;pre.textContent='取得中…'
      try{
        const span=anchor.span, end=Math.min(span.endLine,span.startLine+7)
        const path=[file.id,file.hash,span.startLine,span.startColumn,end,end===span.endLine?span.endColumn:1].join('/')
        const response=await request('/api/range/'+path,{signal})
        if(!response.ok)throw Error('原文を取得できません。')
        const data=await response.json()
        if(signal.aborted)return
        pre.textContent=data.text+(end<span.endLine?'\n…（続きは原文で確認）':'')
        loaded=true
      }catch(error){if(!signal.aborted)pre.textContent=error.message+' 再度開いてください。'}
      finally{loading=false}
    }
    if(restoreExcerpts.has(id))details.open=true
    parent.append(details)
    if(restoreSourceFocus===id){
      restoreSourceFocus=null
      requestAnimationFrame(()=>{if(details.isConnected)summary.focus()})
    }
  }
  function relatedSourceLinks(panel,ref,data){
    for(const link of data.relatedPatterns?.[ref]||[]){
      const state=linkReviewLabel(link.reviewState)
      panel.append(action(link.patternId+(link.checkpointId?' / '+link.checkpointId:'')+' · '+state+' · 検証パタンへ',
        ()=>{if(gapPos.id&&gapPos.view)rememberGapReturn(ref);else offerCaseReturn()
          dialog.close();openPattern(link.patternId,link.requirementId)}))
    }
    for(const link of data.relatedLinks?.[ref]?.items||[]){
      const via=link.patternId?' · 検証パタン '+link.patternId+' ('+linkReviewLabel(link.patternReviewState)+')':''
      const location=' · '+link.artifact+' L'+link.span.startLine+':'+link.span.startColumn
      panel.append(action(link.requirementId+' · '+link.artifactKind+' · '+linkReviewLabel(link.reviewState)+via+location,
        ()=>jump(link.artifact,link.span,[link.requirementId],link.hash,ref)))
    }
    for(const evidence of data.relatedEvidence?.[ref]||[]){
      const label='関連要求の証跡 · '+evidence.runId+' · '+evidence.patternId+' / '+evidence.checkpointId+
        ' · '+evidence.freshness+' · '+evidence.status
      if(evidence.jump)panel.append(action(label+' · 証跡へ',
        ()=>jump(evidence.jump.artifact,evidence.jump.span,[evidence.requirementId],evidence.jump.hash,ref)))
      else panel.append(node('p',label+' · 移動先なし'))
    }
  }
  async function gapEvidence(gap,panel,section,targets=null,existingSignal=null){
    const signal=existingSignal||begin()
    try{
      const query=new URLSearchParams({snapshot:snapshot.snapshotId,gap:gap.id})
      const response=await request('/api/v1/gap-review?'+query,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('原文の根拠を取得できません。')
      const data=await response.json()
      if(signal.aborted)return
      if(data.snapshotId!==snapshot.snapshotId||data.profileId!==snapshot.profileId)
        throw Error('原文の版または profile が異なります。')
      for(const expectation of gap.expectations||[]){
        const row=node('div','');row.append(node('strong',expectation.id+' · 原文 '))
        if(!expectation.sourceAnchorRefs.length)row.append(node('span','根拠未確認'))
        for(const ref of expectation.sourceAnchorRefs){
          const anchor=data.anchors[ref]
          if(anchor){sourceExcerpt(row,ref,anchor,signal);relatedSourceLinks(row,ref,data)}
          else row.append(node('span',ref+' · 根拠未解決'))
        }
        const target=targets?.get(expectation.id)||section
        target.append(row)
      }
      if(!gap.expectations?.length){
        for(const ref of gap.sourceAnchorRefs||[]){
          const anchor=data.anchors[ref]
          if(anchor){sourceExcerpt(section,ref,anchor,signal);relatedSourceLinks(section,ref,data)}
        else section.append(node('span',ref+' · 根拠未解決'))
        }
      }
      if(!section.children.length&&!targets) section.append(node('p','原文の範囲は未確認です。'))
    }catch(error){
      if(!signal.aborted){
        if(targets)for(const target of targets.values())target.append(node('p',error.message))
        else section.replaceChildren(node('p',error.message))
      }
    }
  }
  function conflictCompare(gap){
    gapPos.view='compare'
    const panel=el('detail');panel.replaceChildren()
    panel.append(node('h3',gap.caseRefs[0]+' · 競合する期待'))
    panel.append(node('p','期待は自動採用しません。仕様作成者が優先順位の根拠を確認してください（'+(gap.priorityBasis?'根拠あり':'優先順位の根拠: 未記録')+'）。'))
    if(!gap.expectations||!gap.expectations.length){panel.append(node('p','比較できる期待がありません。'));return}
    const table=node('table',''), head=node('tr','')
    for(const e of gap.expectations)head.append(node('th',e.id))
    table.append(head)
    for(const [label,pick] of [['観測点',e=>e.stepRef+' · '+e.phase+' · '+e.observable],['期待値',e=>expectationValueLabel(e.value)],['根拠',e=>e.sourceAnchorRefs.length?e.sourceAnchorRefs.join(', '):'根拠なし']]){
      const tr=node('tr','')
      for(const e of gap.expectations)tr.append(node('td',label+': '+pick(e)))
      table.append(tr)
    }
    panel.append(table)
    const sourceRow=node('tr',''), targets=new Map()
    for(const e of gap.expectations){
      const cell=node('td','')
      cell.append(node('strong','原文根拠 · '+e.id))
      targets.set(e.id,cell);sourceRow.append(cell)
    }
    table.append(sourceRow)
    gapEvidence(gap,panel,sourceRow,targets)
    panel.append(action('case の時間軸と原文位置を開く',()=>detail(gap.caseRefs[0])))
  }
  function formalGapCompare(gap){
    gapPos.view='compare'
    const panel=el('detail'), signal=begin()
    panel.replaceChildren(node('h3',groupLabels[gap.group]+' · '+gap.id),
      node('p','登録記録 · '+gap.lifecycle+' · '+gap.gapKind),node('p',gap.reason))
    const reviews={candidate:'候補',confirmed:'確認済み',rejected:'却下',stale:'旧版・再確認待ち'}
    panel.append(node('p','正式記録のレビュー · '+(reviews[gap.reviewState]||'候補')+
      (gap.disposition?' · '+gap.disposition:'')))
    if(gap.group==='conflict'){
      panel.append(node('p','競合する規則を比較してください。優先順位は自動決定しません。'))
      const comparison=node('div','')
      comparison.style.cssText='display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:8px'
      for(const rule of gap.conflictRules||[]){
        const card=node('section',''), target=rule.target
        card.append(node('strong',target.kind==='interaction_expectation'?
          target.caseRef+' · '+target.expectationId:target.tableRef+' · '+target.outputId))
        if(rule.available&&rule.cell){
          card.append(node('p','状態 '+rule.cell.specificationState),
            node('p','規則 '+(rule.cell.matchedRuleIds||[]).join(', ')),
            node('p','候補の根拠 '+JSON.stringify(rule.cell.candidateBasis||[])))
        }else if(rule.available&&rule.expectation){
          const e=rule.expectation
          card.append(node('p','観測点 '+e.stepRef+' · '+e.phase+' · '+JSON.stringify(e.observable)),
            node('p','期待 '+JSON.stringify(e.expectation)),
            node('p','根拠 '+(e.expectation.sourceAnchorRefs||[]).join(', ')))
        }else card.append(node('p','規則の内容は未取得です。'))
        comparison.append(card)
      }
      panel.append(comparison)
    }
    if(gap.scopeIncomplete)panel.append(node('p','検索範囲が不完全なため仕様欠落を確定できません。'))
    panel.append(node('p','確認済み範囲: '+(gap.searchScope.inspectedUnitRefs.join(', ')||'なし')+
      ' · 未取得範囲: '+(gap.searchScope.missingUnitRefs.join(', ')||'なし')))
    const sources=node('section','');panel.append(sources)
    gapEvidence(gap,panel,sources,null,signal)
    for(const target of gap.targets){
      if(target.kind==='decision_cell'){
        panel.append(node('p',target.tableRef+' · '+target.outputId+' · '+JSON.stringify(target.selections)))
      }
    }
    for(const id of gap.caseRefs)panel.append(action(id+' · case を開く',()=>detail(id)))
    const audit=node('details',''), history=node('section',''), summary=node('summary','正式承認の履歴')
    audit.append(summary,history);panel.append(audit)
    let loaded=false, pending=false, next=0, version=null
    async function loadHistory(){
      if(pending||signal.aborted)return
      pending=true
      const progress=node('p','履歴を取得中…');history.append(progress)
      try{
        const query=new URLSearchParams({snapshot:snapshot.snapshotId,gap:gap.id,after:String(next)})
        const response=await request('/api/v1/gap-review?'+query,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
        if(!response.ok)throw Error('正式承認履歴を取得できません。')
        const data=await response.json()
        if(signal.aborted)return
        if(data.snapshotId!==snapshot.snapshotId||data.profileId!==snapshot.profileId||data.gapId!==gap.id||
          version&&version!==data.digest)throw Error('記録の版が変わりました。開き直してください。')
        version=data.digest;progress.remove();loaded=true
        if(next===0){
          history.append(node('p','版 '+data.revision+' · '+(reviews[data.state.review]||data.state.review)+
            (data.state.disposition?' · '+data.state.disposition:'')))
          if(data.actions?.length){
            const form=node('section',''), select=document.createElement('select')
            for(const entry of data.actions){
              const option=document.createElement('option');option.value=entry.id
              option.textContent=entry.action+' · '+entry.id+' · '+entry.reason;select.append(option)
            }
            const actor=document.createElement('input');actor.placeholder='承認者 ID'
            const ack=document.createElement('input');ack.type='checkbox'
            const label=node('label','限定された検索範囲を確認した ');label.append(ack)
            const status=node('p','')
            const queue=[...el('gaplist').querySelectorAll('[data-gap-id]')]
            const index=queue.findIndex(item=>item.dataset.gapId===gap.id)
            const nextTarget=index>=0?queue[index+1]:null
            const nextOffset=index>=0&&index===queue.length-1?gapPos.next:null
            const queueGroup=gapPos.group
            const submit=action('正式操作を記録',()=>record(false))
            const saveNext=action('記録して次へ',()=>record(true))
            saveNext.disabled=!nextTarget&&nextOffset===null
            async function record(advance){
              if(!actor.value.trim()){status.textContent='承認者 ID が必要です。';return}
              submit.disabled=true;saveNext.disabled=true
              try{
                let following=null
                if(advance&&!nextTarget&&nextOffset!==null){
                  const response=await request('/api/v1/gaps?'+gapListQuery(queueGroup,nextOffset),
                    {signal,headers:{'X-SAEL-Session':snapshot.session||''}})
                  if(!response.ok)throw Error('次の対象を取得できません。記録は行っていません。')
                  const page=await response.json()
                  if(page.snapshotId!==snapshot.snapshotId)throw Error('対象の版が変わりました。')
                  following=page.gaps[0]
                  if(!following)throw Error('次の対象がありません。記録は行っていません。')
                }
                const response=await request('/api/v1/gap-review',{method:'POST',signal,
                  headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
                  body:JSON.stringify({snapshotId:snapshot.snapshotId,gapId:gap.id,actionId:select.value,
                    digest:data.digest,actor:actor.value.trim(),acknowledged:ack.checked})})
                if(response.status===409)throw Error('版または承認履歴が変わりました。開き直してください。')
                if(response.status===403)throw Error('承認権限がありません。')
                if(!response.ok)throw Error('操作を記録できません。根拠と操作を確認してください。')
                const result=await response.json()
                status.textContent=result.applied?'記録済み。履歴を開き直してください。':'限定範囲の確認待ちです。'
                if(result.applied){
                  select.disabled=true;actor.disabled=true;ack.disabled=true
                  if(advance&&nextTarget?.isConnected&&!signal.aborted){
                    nextTarget.click();nextTarget.focus({preventScroll:true});return
                  }
                  if(advance&&following&&!signal.aborted){
                    const start=Math.max(0,nextOffset-(gapPos.state!=='all'&&gapPos.state!==result.state.review?1:0))
                    gapPos.id=following.id
                    const found=await gapList(queueGroup,start,following.id)
                    if(!found&&!signal.aborted){
                      gapPos.id=following.id
                      if(following.formal)formalGapCompare(following)
                      else if(following.group==='conflict')conflictCompare(following)
                      else gapCompare(following)
                    }
                    return
                  }
                  status.append(action('最新の履歴を表示',()=>formalGapCompare({...gap,
                    reviewState:result.state.review,disposition:result.state.disposition})))
                  return
                }
              }catch(error){if(!signal.aborted)status.textContent=error.message}
              finally{if(!select.disabled){submit.disabled=false;saveNext.disabled=!nextTarget&&nextOffset===null}}
            }
            form.append(node('h4','登録済み正式操作'),select,actor,label,submit,saveNext,status);panel.append(form)
          }
        }
        for(const entry of data.history){
          const item=node('section','')
          item.append(node('strong',entry.action+' · '+(entry.applied?'適用':'保留')+' · '+(entry.actorId||'記録なし')),
            node('p','版 '+entry.gapRevision+' · '+(entry.at||'日時未記録')+' · '+entry.actionId),
            node('p',entry.reason||'理由未記録'))
          history.append(item)
        }
        next=data.next
        if(next!==null)history.append(action('次の履歴',event=>{event.currentTarget.remove();loadHistory()}))
        else if(!data.history.length&&next===null)history.append(node('p','履歴はありません。'))
      }catch(error){
        if(!signal.aborted){
          progress.textContent=error.message
          history.append(action('履歴を再取得',event=>{event.currentTarget.remove();progress.remove();loadHistory()}))
        }
      }finally{pending=false}
    }
    audit.ontoggle=()=>{if(audit.open&&!loaded)loadHistory()}
  }
  function gapCompare(gap){
    gapPos.view='compare'
    const panel=el('detail');panel.replaceChildren(node('h3',groupLabels[gap.group]+' · '+gap.id))
    panel.append(node('p',gap.group==='unknown'?'期待値が不明です。原文を確認してください。':gap.group==='basis_unconfirmed'?'根拠未確認です。仕様欠落とは判定しません。':
      '未定義の候補です。原文と検索範囲を確認してください。'))
    const sources=node('section','');panel.append(sources)
    gapEvidence(gap,panel,sources)
    if(gap.caseRefs[0])panel.append(action('case の時間軸と原文位置を開く',()=>detail(gap.caseRefs[0])))
  }
  function gapListQuery(group,start){
    return new URLSearchParams({snapshot:snapshot.snapshotId,start:String(start),size:'20',...(group?{group}:{}),
      ...(gapPos.code?{code:gapPos.code}:{}),...(gapPos.q?{q:gapPos.q}:{}),
      ...(gapPos.state!=='all'?{state:gapPos.state}:{}),...(gapPos.assignee?{assignee:gapPos.assignee}:{})})
  }
  async function gapList(group,start=0,focusId=null){
    gapPos.group=group;gapPos.start=start
    gapController?.abort();gapController=new AbortController()
    const signal=gapController.signal, box=el('gaplist')
    try{
      const query=gapListQuery(group,start)
      const res=await request('/api/v1/gaps?'+query,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!res.ok)throw Error('仕様不足の候補を取得できません。')
      const data=await res.json()
      if(signal.aborted)return
      if(data.snapshotId!==snapshot.snapshotId)throw Error('候補の版が変わりました。閉じて開き直してください。')
      gapPos.next=data.next
      box.replaceChildren(node('p','候補 '+(data.candidate||0)+' · 未判定 '+(data.undecided||0)+
        ' · 確認済み '+data.confirmed+' · 解決済み '+data.resolved+
        ' · リスク受容 '+(data.acceptedRisk||0)+'。検証結果は別に管理します。'))
      const filter=document.createElement('form')
      filter.setAttribute('aria-label','候補の絞り込み')
      const codeField=document.createElement('input')
      codeField.name='code';codeField.maxLength=40;codeField.pattern='[a-z_]{0,40}';codeField.value=gapPos.code
      codeField.setAttribute('aria-label','診断種別')
      const stateField=document.createElement('select')
      stateField.name='state';stateField.setAttribute('aria-label','状態')
      for(const [value,label] of [['all','すべての状態'],['candidate','候補'],['confirmed','確認済み'],['rejected','却下'],['stale','未判定(再評価待ち)']]){
        const option=document.createElement('option');option.value=value;option.textContent=label;option.selected=gapPos.state===value
        stateField.append(option)
      }
      const assigneeField=document.createElement('input')
      assigneeField.name='assignee';assigneeField.maxLength=100;assigneeField.value=gapPos.assignee
      assigneeField.setAttribute('aria-label','担当')
      const qField=document.createElement('input')
      qField.name='q';qField.maxLength=100;qField.value=gapPos.q;qField.setAttribute('aria-label','検索')
      const apply=document.createElement('button')
      apply.type='submit';apply.textContent='絞り込む'
      filter.append(codeField,stateField,assigneeField,qField,apply)
      filter.addEventListener('submit',event=>{
        event.preventDefault()
        if(!codeField.checkValidity())return
        gapPos.code=codeField.value.trim();gapPos.q=qField.value.trim()
        gapPos.state=stateField.value;gapPos.assignee=assigneeField.value.trim()
        gapPos.id=null;gapPos.view=null;restoreExcerpts.clear()
        controller?.abort();el('detail').replaceChildren()
        gapList(gapPos.group,0)
      })
      box.append(filter)
      const bar=node('div','')
      for(const key of Object.keys(groupLabels)){
        const b=action(groupLabels[key]+' '+(data.counts[key]||0),()=>{
          gapPos.id=null;gapPos.view=null;restoreExcerpts.clear()
          controller?.abort();el('detail').replaceChildren()
          gapList(key,0)
        })
        b.setAttribute('aria-pressed',String(group===key));b.dataset.gapGroup=key;bar.append(b)
      }
      gapArrowNavigation(bar,'button')
      box.append(bar)
      if(group){
        const list=node('ul','')
        for(const g of data.gaps){
          const li=node('li',''), first=g.caseRefs[0];li.append(action((first||'(case なし)')+' · '+(g.code||g.gapKind)+(g.archived?' · 過去の候補':'')+(g.expectationRefs.length?' · '+g.expectationRefs.join(', '):''),()=>{gapPos.id=g.id;if(g.formal)formalGapCompare(g);else if(g.group==='conflict')conflictCompare(g);else gapCompare(g)}))
          li.firstChild.dataset.gapId=g.id
          if(!g.formal)li.append(action('手動レビュー',()=>{gapPos.id=g.id;reviewGap(g.id)}))
          list.append(li)
        }
        gapArrowNavigation(list,'[data-gap-id]')
        if(!data.gaps.length)list.append(node('li','この区分の候補はありません。'))
        box.append(list)
        if(start)box.append(action('前の候補',()=>gapList(group,Math.max(0,start-20))))
        if(data.next!==null)box.append(action('次の候補',()=>gapList(group,data.next)))
      }
      const back=focusId&&[...box.querySelectorAll('[data-gap-id]')].find(b=>b.dataset.gapId===focusId)
      if(back){
        const selected=data.gaps.find(g=>g.id===focusId)
        if(selected){
          if(gapPos.view==='review'&&!selected.formal)await reviewGap(selected.id)
          else if(selected.formal)formalGapCompare(selected)
          else if(selected.group==='conflict')conflictCompare(selected)
          else gapCompare(selected)
        }
        back.focus();back.scrollIntoView({block:'nearest'})
      }
      else if(group)box.querySelector('[data-gap-group="'+group+'"]')?.focus()
      return !!back
    }catch(error){fail(error,signal);return false}
  }
  async function reviewGap(id){
    gapPos.view='review'
    reviewCapture=null
    const signal=begin(), panel=el('detail')
    panel.replaceChildren(node('p','レビュー情報を取得中…'))
    try{
      const q=new URLSearchParams({snapshot:snapshot.snapshotId,gap:id})
      const res=await request('/api/v1/gap-review?'+q,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!res.ok)throw Error('レビュー情報を取得できません。')
      const data=await res.json()
      if(signal.aborted)return
      if(data.snapshotId!==snapshot.snapshotId||data.profileId!==snapshot.profileId)throw Error('根拠の版または profile が異なります。')
      const {gap,state}=data
      const form=node('form',''), reason=document.createElement('textarea'), actor=document.createElement('input')
      const decision=document.createElement('select'), ref=document.createElement('select')
      const stale=state.review==='stale'
      const labels={reassess:'現行版で候補を再評価',confirm:'不足を確認',reject:'反証により却下',
        request_input:'追加情報を依頼',accept_risk:'理由を記録してリスクを受容',reopen:'レビューを再開',
        awaiting_change:'変更待ちにする',draft_ready:'修正下書きを関連付け',
        recheck:'現行版で再確認',resolve:'診断解消を記録'}
      for(const value of data.actions){
        const label=labels[value]||value
        const o=node('option',label);o.value=value;decision.append(o)
      }
      const none=node('option','根拠を選択');none.value='';ref.append(none)
      for(const key of [...gap.sourceAnchorRefs,...gap.caseRefs]){
        const o=node('option',key);o.value=key;ref.append(o)
      }
      const limited=document.createElement('input');limited.type='checkbox'
      const consent=document.createElement('input');consent.type='checkbox';consent.required=true
      const label=(text,control)=>{const l=node('label',text);l.append(control);return l}
      const status=node('p',state.review+' · '+state.disposition+' · r'+state.revision)
      panel.replaceChildren(node('strong',id+' · '+gap.code),status)
      for(const question of data.questions||[]){
        const section=node('section','')
        const types={missing:'期待の不足',conflict:'規則の競合',ambiguity:'複数解釈',
          scope:'根拠・範囲',target_unknown:'対象不明'}
        section.append(node('h3','確認する質問 · '+(types[question.kind]||question.kind)),
          node('p',question.question),node('small','未解決 · 期待値は確定していません。'))
        const evidence=question.evidence||{}
        section.append(node('p','ケース: '+((evidence.caseRefs||[]).join(', ')||'未確認')+
          ' · 期待: '+((evidence.expectationRefs||[]).join(', ')||'未登録')))
        panel.append(section)
      }
      if(data.recheck)panel.append(node('p',data.recheck.available===false?
        '現行版の再確認を実行できません。元のケースまたは期待を確認してください。':data.recheck.diagnosticPresent?
        '現行版にも対象診断があります。':'現行版では対象診断を検出しませんでした。'))
      for(const e of gap.expectations||[]){
        const row=node('p',e.id+' · '+e.observable+' · '+e.phase+' · '+expectationValueLabel(e.value))
        panel.append(row)
        if(e.typedExpectation?.reason)panel.append(node('p','期待値の理由 · '+e.typedExpectation.reason))
      }
      for(const key of gap.sourceAnchorRefs){
        const anchor=data.anchors[key]
        if(anchor)sourceExcerpt(panel,key,anchor,signal)
        else panel.append(node('span',key+' · 根拠未解決'))
      }
      if(data.basis){
        const basisSection=node('section','')
        basisSection.append(node('h3','根拠の取得状況'))
        for(const line of basisLines(data.basis))basisSection.append(node('p',line))
        for(const [anchor,span] of Object.entries(data.basis.sourceSpans||{})){
          const artifact=data.basis.sourceRefs?.[anchor]
          if(artifact)basisSection.append(action(anchor+' · 原文 L'+span.startLine,
            ()=>jump(artifact,span,[anchor])))
        }
        panel.append(basisSection)
      }
      if(data.downstream){
        const section=node('section','')
        section.append(node('h3','RTL・検証の対応状況'))
        const states={partial:'\u4e00\u90e8\u627f\u8a8d',no_link:'未関連付け',candidate_only:'候補のみ',approved:'承認リンクあり'}
        for(const [key,label] of [['rtl','RTL'],['verification','検証']]){
          const standing=data.downstream[key]
          section.append(node('strong',label+' · '+(states[standing.status]||standing.status)))
          for(const [req,state] of Object.entries(standing.byRequirement||{})){
            section.append(node('p',req+' · '+(states[state]||state)))
          }
          for(const target of standing.targets||[]){
            section.append(action(target.traceId+' · '+target.anchorId+' · '+target.decision,
              ()=>jump(target.artifact,target.span)))
          }
          if(standing.targetCount>(standing.targets||[]).length)
            section.append(node('small','先頭50範囲を表示しています。'))
        }
        for(const [id,work] of Object.entries(data.downstream.obligationWork||{})){
          section.append(node('p',id+' · '+work.requirementId+' · RTL: '+(states[work.rtl]||work.rtl)
            +' · 検証: '+(states[work.verification]||work.verification)
            +' · パタン: '+(work.patternIds.join(', ')||'未登録')))
        }
        if(data.downstream.obligationWorkCount>Object.keys(data.downstream.obligationWork||{}).length)
          section.append(node('small','先頭50義務を表示しています。'))
        section.append(node('p','仕様の診断解消と RTL・検証の対応は独立しています。実行結果は未評価です。'))
        panel.append(section)
      }
      if(stale&&!data.recheck)panel.append(node('p','根拠版が変わりました。旧履歴を保持して現行版の候補を作成します。'))
      if(!data.actions.length){panel.append(node('p','利用できる操作はありません。'));return}
      actor.required=true;actor.maxLength=100;reason.required=true;reason.maxLength=2000
      const submit=node('button','レビューを記録');submit.type='submit'
      const riskNotice=node('p','リスク受容は仕様や検証の合格を示しません。')
      const draftRef=document.createElement('input'), choices=document.createElement('datalist')
      choices.id='gap-draft-references';draftRef.setAttribute('list',choices.id)
      draftRef.placeholder='GDR-…:revision'
      for(const value of data.drafts||[]){const option=document.createElement('option');option.value=value;choices.append(option)}
      const draftLabel=label('保存済み下書きの ID と版',draftRef)
      const counterRef=document.createElement('input')
      counterRef.placeholder='ANC-…'
      const counterLabel=label('反証となる仕様原文アンカー ID',counterRef)
      const counterPicker=node('section','')
      const sourceFile=document.createElement('select'), sourceQuery=document.createElement('input')
      const fileQuery=document.createElement('input'), fileNext=node('button','次のファイル')
      const filePrev=node('button','前のファイル')
      const fileStatus=node('small','')
      fileQuery.placeholder='仕様ファイル名・ID'
      fileNext.type=filePrev.type='button'
      sourceQuery.placeholder='アンカー ID・行番号'
      let filesLoaded=false, fileCursor=null, fileHistory=[]
      function loadFiles(start=0){
        filesLoaded=true
        const page=searchArtifactPage(artifactCatalog,{kind:'spec',query:fileQuery.value,start})
        sourceFile.replaceChildren()
        for(const file of page.items){
          const option=node('option',file.path||file.id);option.value=file.id;sourceFile.append(option)
        }
        fileCursor=page.next;fileNext.hidden=fileCursor===null
        filePrev.hidden=!fileHistory.length
        fileStatus.textContent=page.items.length+' 件表示'+(fileCursor===null?'':' · 続きあり')
        findCounter.disabled=!page.items.length
      }
      const findCounter=node('button','仕様原文を検索'), counterResults=node('div','')
      findCounter.type='button'
      let fileStart=0
      fileQuery.oninput=()=>{counterTicket++;counterResults.replaceChildren();fileHistory=[];fileStart=0;loadFiles()}
      fileNext.onclick=()=>{if(fileCursor!==null){counterTicket++;counterResults.replaceChildren()
        fileHistory.push(fileStart);fileStart=fileCursor;loadFiles(fileStart)}}
      filePrev.onclick=()=>{if(fileHistory.length){counterTicket++;counterResults.replaceChildren()
        fileStart=fileHistory.pop();loadFiles(fileStart)}}
      sourceFile.onchange=()=>{counterTicket++;counterResults.replaceChildren()}
      counterPicker.append(label('ファイル検索',fileQuery),filePrev,fileNext,fileStatus,
        label('仕様ファイル',sourceFile),label('範囲検索',sourceQuery),findCounter,counterResults)
      let counterTicket=0
      async function findCounterEvidence(start=0){
        const ticket=++counterTicket, artifact=sourceFile.value
        counterResults.textContent='原文範囲を取得中…'
        try{
          const query=new URLSearchParams({q:sourceQuery.value.trim(),start})
          const response=await request('/api/browse/'+snapshot.snapshotId+'/anchor-catalog/'+artifact+'?'+query,{signal})
          if(!response.ok)throw Error('原文範囲を取得できません。')
          const page=await response.json()
          if(signal.aborted||ticket!==counterTicket)return
          counterResults.replaceChildren()
          if(!page.items.length)counterResults.append(node('small','このページに該当範囲はありません。'))
          for(const item of page.items){
            const choose=node('button',item.label);choose.type='button'
            choose.onclick=async()=>{
              counterRef.value=item.id
              const file=artifactCatalog.get(item.artifact), s=item.snapshot.span
              if(!file){counterResults.textContent='仕様ファイルの版が変わりました。';return}
              const preview=node('pre','原文を取得中…')
              counterResults.replaceChildren(preview)
              try{
                const path=[s.startLine,s.startColumn,s.endLine,s.endColumn].join('/')
                const response=await request('/api/range/'+item.artifact+'/'+file.hash+'/'+path,{signal})
                if(!response.ok)throw Error('原文を取得できません。')
                const result=await response.json()
                if(!signal.aborted&&preview.isConnected)preview.textContent=result.text
              }catch(error){if(!signal.aborted)preview.textContent=error.message}
              const open=action('仕様原文へ移動',()=>jump(item.artifact,s))
              open.type='button';counterResults.append(open)
            }
            counterResults.append(choose)
          }
          if(page.next!==null){
            const next=node('button','次の範囲');next.type='button'
            next.onclick=()=>findCounterEvidence(page.next);counterResults.append(next)
          }
        }catch(error){if(!signal.aborted&&ticket===counterTicket)counterResults.textContent=error.message}
      }
      findCounter.onclick=()=>findCounterEvidence()
      const refLabel=label('関連根拠',ref)
      const showRisk=()=>{
        riskNotice.hidden=decision.value!=='accept_risk'
        draftLabel.hidden=decision.value!=='draft_ready'
        draftRef.required=!draftLabel.hidden
        counterLabel.hidden=decision.value!=='reject'
        counterPicker.hidden=decision.value!=='reject'
        if(!counterPicker.hidden&&!filesLoaded)loadFiles()
        counterRef.required=!counterLabel.hidden
        refLabel.hidden=decision.value==='reject'||decision.value==='draft_ready'
      }
      decision.onchange=showRisk;showRisk()
      // Source navigation can close this dialog. Restore only against the same
      // gap revision, and require a fresh confirmation before submitting.
      if(reviewResume?.id===id){
        const saved=reviewResume;reviewResume=null
        if(canRestoreGapReview(saved,id,data.snapshotId,state.revision,state.digest)){
          actor.value=saved.actor;reason.value=saved.reason
          if(data.actions.includes(saved.action))decision.value=saved.action
          ref.value=saved.ref;draftRef.value=saved.draft;counterRef.value=saved.counter
          limited.checked=false;consent.checked=false;showRisk()
          panel.append(node('p','原文から戻りました。判断内容を再確認してください。'))
        }else panel.append(node('p','版が変わったため、以前の入力は復元していません。'))
      }
      reviewCapture=()=>({id,snapshot:data.snapshotId,digest:state.digest,revision:state.revision,
        actor:actor.value,reason:reason.value,action:decision.value,ref:ref.value,
        draft:draftRef.value,counter:counterRef.value})
      form.append(label('担当者名',actor),label('判断',decision),refLabel,counterLabel,counterPicker,label('理由',reason),
        riskNotice,draftLabel,choices,label('取得できた範囲に限定した判断であることを確認',limited),label('内容を確認して記録する',consent),submit)
      let pending=null
      form.onsubmit=async event=>{
        event.preventDefault()
        if(submit.disabled)return
        const fields={gapId:id,expectedRevision:state.revision,expectedDigest:state.digest,
          previousActionId:state.head,snapshotId:data.snapshotId,profileId:data.profileId,
          action:decision.value,reason:reason.value,actorId:actor.value,
          relatedRefs:decision.value==='draft_ready'?[draftRef.value.trim()]:
            decision.value==='reject'?[counterRef.value.trim()]:(ref.value?[ref.value]:[]),
          limitedScopeAcknowledged:limited.checked,confirmedByUser:consent.checked,
          ...(stale?{expectedCurrentDigest:data.currentDigest}:
            data.recheck?{expectedCurrentDigest:data.recheck.digest}:{})}
        const signature=JSON.stringify(fields)
        if(!pending||pending.signature!==signature)pending={signature,id:'GA-'+crypto.randomUUID().replaceAll('-','').toUpperCase()}
        submit.disabled=true
        try{
          const response=await request('/api/v1/gap-review',{method:'POST',signal,
            headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
            body:JSON.stringify({...fields,id:pending.id})})
          if(response.status===409){status.textContent='版競合です。候補を開き直してください。';return}
          if(!response.ok)throw Error('記録できません。根拠と限定範囲の確認を確認してください。')
          const result=await response.json()
          if(!result.applied){status.textContent='限定範囲の確認が必要です。';return}
          if(stale){reviewGap(id);return}
          status.textContent=result.state.review+' · '+result.state.disposition+' · 記録済み'
          reviewCapture=null;reviewResume=null
          form.remove()
          panel.append(action('次のレビュー操作',()=>reviewGap(id)))
        }catch(error){if(!signal.aborted)status.textContent=error.message}
        finally{submit.disabled=false}
      }
      panel.append(form)
    }catch(error){if(!signal.aborted)panel.replaceChildren(node('p',error.message))}
  }
  async function exportAll(type){
    exportController?.abort()
    const active=exportController=new AbortController(), signal=active.signal
    const gaps=gapsOnly, draft=el('draft-view').checked?draftRevision:null, execution=el('execution').value,
      specification=el('specification').value
    const scope=interactionExportScope({pair:selectedPair,kind,multiOps:multiMode?multiSelection:null})
    const exportScope={...scope.params,execution:execution||'all',specification:specification||'all',...(gaps?{gaps:'1'}:{}),
      snapshot:snapshot.snapshotId,...(draft?{draft:String(draft)}:{})}
    let expectedDigest=digest, writable=null
    el('export-csv').disabled=el('export-json').disabled=true
    el('export-cancel').hidden=false
    status.textContent=scope.label+' · 出力を準備中…'
    try{
      const fetchPage=async(start,size)=>{
        const query=new URLSearchParams({snapshot:snapshot.snapshotId,start:String(start),size:String(size),
          ...scope.params,...(gaps?{gaps:'1'}:{}),...(draft?{draft:String(draft)}:{}),execution:execution||'all',specification:specification||'all'})
        const response=await requestInteractionPage(query,{signal,
          headers:{'X-SAEL-Session':snapshot.session||''}})
        if(!response.ok)throw Error('出力ページを取得できません。')
        const data=await response.json()
        if(signal.aborted||data.snapshotId!==snapshot.snapshotId||expectedDigest&&data.previewDigest!==expectedDigest)
          throw Error('候補の版が変わりました。開き直してください。')
        expectedDigest=data.previewDigest
        return data
      }
      if(typeof window.showSaveFilePicker==='function'){
        const mime=type==='json'?'application/json':'text/csv'
        const handle=await window.showSaveFilePicker({suggestedName:'interaction-cases.'+type,
          types:[{description:type.toUpperCase(),accept:{[mime]:['.'+type]}}]})
        if(signal.aborted)return
        writable=await handle.createWritable()
        const result=await streamInteractionExport(fetchPage,chunk=>writable.write(chunk),type,gaps,signal,
          ({count,total})=>{status.textContent=scope.label+' · 出力中 · '+count+' / '+total+' 件'},true,exportScope)
        if(signal.aborted)throw Error('出力を中止しました。')
        await writable.close();writable=null
        status.textContent=scope.label+' · '+result.count+' 件を出力しました。'
        return
      }
      const all=[]
      let start=0, truncated=false
      for(let page=0;page<20&&start!==null;page++){
        const data=await fetchPage(start,100)
        if(signal.aborted||!Array.isArray(data.cases)||data.cases.length>100||
          data.next!==null&&data.next<=start)throw Error('出力ページの位置が無効です。')
        all.push(...data.cases);start=data.next
        if(start===null)break
        if(page===19){truncated=true;status.textContent='上限（2,000件）で打ち切りました。出力は不完全です。'}
      }
      if(signal.aborted)return
      const text=interactionExport(all,type,gaps,truncated,true,exportScope)
      const url=URL.createObjectURL(new Blob([text],{type:type==='json'?'application/json':'text/csv;charset=utf-8'}))
      const a=document.createElement('a');a.href=url;a.download='interaction-cases.'+type;a.click()
      setTimeout(()=>URL.revokeObjectURL(url),1000)
      if(!status.textContent.includes('不完全'))status.textContent=scope.label+' · '+all.length+' 件を出力しました。'
    }catch(error){
      if(writable){try{await writable.abort()}catch{}}
      if(!signal.aborted&&error.name!=='AbortError')status.textContent=error.message
      else if(signal.aborted)status.textContent='出力を中止しました。'
    }finally{
      if(exportController===active){
        el('export-csv').disabled=el('export-json').disabled=false;el('export-cancel').hidden=true
      }
    }
  }
  el('gaps').onchange=e=>{gapsOnly=e.target.checked;matrix()}
  el('execution').onchange=()=>matrix()
  el('specification').onchange=()=>matrix()
  el('export-csv').onclick=()=>exportAll('csv')
  el('export-json').onclick=()=>exportAll('json')
  el('export-cancel').onclick=()=>exportController?.abort()
  function offerCaseReturn(){
    if(!caseResume||gapPos.group!==null||gapPos.id&&gapPos.view)return
    const saved={...caseResume,...caseResume.capture?.(),context:{...evidenceContext,previewDigest:digest},digest}
    returnToCase?.remove()
    returnToCase=action('動作組合の観測点へ戻る',()=>{
      returnToCase?.remove();returnToCase=null
      if(!interactionContextMatches(saved.context,snapshot,saved.digest)){
        status.textContent='元の版を確認できません。';return
      }
      dialog.showModal()
      detail(saved.id,saved.start,null,saved,saved.digest)
    })
    const notice=document.getElementById('notice')
    if(notice)notice.after(returnToCase)
    else document.body.prepend(returnToCase)
  }
  function rememberGapReturn(focusId){
    gapPos.resume=true
    const captured=gapPos.view==='review'&&reviewCapture?reviewCapture():null
    reviewResume=captured?.id===gapPos.id?captured:null
    restoreSourceFocus=focusId||null
    restoreExcerpts=new Set([...el('detail').querySelectorAll('details[open][data-source-anchor]')]
      .map(item=>item.dataset.sourceAnchor))
    returnToGap?.remove()
    returnToGap=action('仕様不足レビューへ戻る',()=>{returnToGap.remove();returnToGap=null;button.click()})
    returnToGap.type='button'
    const notice=document.getElementById('notice')
    if(notice)notice.after(returnToGap)
    else document.body.prepend(returnToGap)
  }
  function jump(artifact,span,relatedIds=[],hash=artifactCatalog.get(artifact)?.hash,focusId=null){
    if(!hash||artifactCatalog.get(artifact)?.hash!==hash){
      status.textContent='原文の版が変わりました。候補を開き直してください。'
      return
    }
    if(!interactionContextMatches(evidenceContext,snapshot)){
      status.textContent='根拠のプロジェクトまたは版を確認できません。候補を開き直してください。'
      return
    }
    if(gapPos.id&&gapPos.view)rememberGapReturn(focusId)
    else offerCaseReturn()
    dialog.close()
    window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact,span,hash,relatedIds,search:true,focusSource:true,
      sourceContext:{...evidenceContext}}}))
  }
  async function editDraft(caseId,expectationId,anchorId,previewDigest){
    const signal=begin(), panel=el('detail')
    panel.replaceChildren(node('p','修正案の根拠を取得中…'))
    try{
      const query=new URLSearchParams({snapshot:snapshot.snapshotId,case:caseId,expectation:expectationId})
      const response=await request('/api/v1/gap-drafts?'+query,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('修正案の根拠を取得できません。')
      const ctx=await response.json()
      if(signal.aborted)return
      if(ctx.snapshotId!==snapshot.snapshotId||ctx.previewDigest!==previewDigest||!ctx.anchors[anchorId])
        throw Error('根拠の版が変わりました。候補を開き直してください。')
      const anchor=ctx.anchors[anchorId], form=node('form',''), original=node('pre',anchor.text)
      const selection=document.createElement('select'), replacement=document.createElement('textarea')
      const reason=document.createElement('textarea'), status=node('p','原文は変更されません。')
      const rebasePanel=node('section',''), oldText=node('pre',''), acknowledge=document.createElement('input')
      acknowledge.type='checkbox'
      const rebaseLabel=node('label','旧版と現行原文を確認して新しい版へ引き継ぐ')
      rebaseLabel.append(acknowledge);rebasePanel.append(node('p','旧版の原文'),oldText,rebaseLabel);rebasePanel.hidden=true
      const fresh=document.createElement('option');fresh.value='';fresh.textContent='新しい修正案';selection.append(fresh)
      const drafts=[]
      function addDraft(d){
        if(d.anchorId!==anchorId||drafts.some(item=>item.draftId===d.draftId))return
        drafts.push(d)
        const option=document.createElement('option');option.value=d.draftId
        const stale=d.snapshotId!==ctx.snapshotId||d.previewDigest!==ctx.previewDigest||d.profileId!==ctx.profileId
        option.textContent=d.draftId+' · r'+d.revision+(stale?' · 旧版':'')
        option.disabled=d.profileId!==ctx.profileId;selection.append(option)
      }
      ctx.drafts.forEach(addDraft)
      let nextOffset=ctx.nextDraftOffset
      const more=action('以前の修正案をさらに取得',async()=>{
        if(nextOffset===null)return
        more.disabled=true
        try{
          const q=new URLSearchParams({snapshot:snapshot.snapshotId,case:caseId,expectation:expectationId,offset:String(nextOffset)})
          const res=await request('/api/v1/gap-drafts?'+q,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
          if(!res.ok)throw Error('修正案を取得できません。')
          const page=await res.json()
          if(page.previewDigest!==ctx.previewDigest||page.snapshotId!==ctx.snapshotId)throw Error('根拠の版が変わりました。')
          page.drafts.forEach(addDraft);nextOffset=page.nextDraftOffset;more.hidden=nextOffset===null
        }catch(error){if(!signal.aborted)status.textContent=error.message}
        finally{more.disabled=false}
      })
      more.type='button';more.hidden=nextOffset===null
      const historyPanel=node('section','')
      let historyCursor=null, historyDraft=null
      const historyButton=action('修正案の履歴を表示',async()=>{
        const id=selection.value
        if(!id)return
        historyButton.disabled=true
        try{
          const q=new URLSearchParams({snapshot:snapshot.snapshotId,case:caseId,expectation:expectationId,draft:id})
          if(historyDraft===id&&historyCursor!==null)q.set('before',String(historyCursor))
          const res=await request('/api/v1/gap-drafts?'+q,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
          if(!res.ok)throw Error('修正案の履歴を取得できません。')
          const data=await res.json()
          if(signal.aborted||selection.value!==id)return
          if(historyDraft!==id)historyPanel.replaceChildren()
          historyDraft=id;historyCursor=data.nextBefore
          for(const revision of data.history){
            const entry=node('details','')
            entry.append(node('summary','r'+revision.revision+' · '+revision.createdAt),
              node('p','当時の原文'),node('pre',revision.anchor.text),
              node('p','修正案'),node('pre',revision.replacement),node('p',revision.reason))
            historyPanel.append(entry)
          }
          historyButton.textContent=historyCursor===null?'履歴を表示済み':'以前の履歴を取得'
          historyButton.disabled=historyCursor===null
        }catch(error){if(!signal.aborted)status.textContent=error.message}
        finally{if(historyCursor!==null)historyButton.disabled=false}
      })
      historyButton.type='button';historyButton.disabled=true
      const exportButton=action('保存済み修正案をレビュー用に出力',async()=>{
        const d=drafts.find(item=>item.draftId===selection.value)
        if(!d||exportButton.disabled)return
        exportButton.disabled=true
        try{
          const q=new URLSearchParams({snapshot:snapshot.snapshotId,case:caseId,expectation:expectationId,
            draft:d.draftId,export:String(d.revision)})
          const res=await request('/api/v1/gap-drafts?'+q,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
          if(!res.ok)throw Error('版または原文が変わりました。修正案を開き直してください。')
          const packet=await res.json()
          if(signal.aborted)return
          const url=URL.createObjectURL(new Blob([JSON.stringify(packet,null,2)+'\n'],{type:'application/json'}))
          const link=document.createElement('a');link.href=url;link.download=d.draftId+'-r'+d.revision+'-review.json';link.click()
          setTimeout(()=>URL.revokeObjectURL(url),1000)
          status.textContent='レビュー用差分を出力しました。原文は未変更です。'
        }catch(error){if(!signal.aborted)status.textContent=error.message}
        finally{updateExport()}
      })
      exportButton.type='button'
      const bundleButton=action('一括レビューに追加',()=>{
        const d=drafts.find(item=>item.draftId===selection.value)
        if(!d||bundleButton.disabled||bundleBusy)return
        const message=el('bundle-status')
        if(!bundle.has(d.draftId)&&bundle.size>=20){message.textContent='一括レビューは20件までです。';return}
        bundle.set(d.draftId,{caseId,expectationId,draftId:d.draftId,revision:d.revision})
        renderBundle();message.textContent='修正案を一括レビューに追加しました。'
      })
      bundleButton.type='button'
      const impactPanel=node('section',''), recheckList=node('section',''), recheckReason=document.createElement('textarea')
      recheckReason.maxLength=2000
      const sessionHeaders={'X-SAEL-Session':snapshot.session||''}
      const selectedDraft=()=>drafts.find(item=>item.draftId===selection.value)
      function renderRechecks(items){
        recheckList.replaceChildren(node('p','再確認の記録(原文・ギャップ状態は変更されません)'))
        for(const r of items){
          const entry=node('details','')
          entry.append(node('summary',r.createdAt+' · r'+r.revision+' · '+(r.outcome==='current'?'現行':'旧版')+' · 解消: なし'),
            node('p',r.reason))
          if(r.conflict)entry.append(node('p',r.conflict))
          if(r.impact)entry.append(node('p','要求 '+r.impact.requirements.total+' · 義務 '+r.impact.obligations.total+
            ' · パターン '+r.impact.patterns.total+' · ギャップ '+r.impact.gapCount+
            ' · RTL未承認の要求 '+(r.impact.rtl.unapprovedRequirementCount??'未記録')+
            ' · 検証未承認の要求 '+(r.impact.verification.unapprovedRequirementCount??'未記録')))
          if(r.currentImpact)entry.append(node('p','現行版での影響(候補・未評価): 要求 '+r.currentImpact.requirements.total+
            ' · 義務 '+r.currentImpact.obligations.total+' · ギャップ '+r.currentImpact.gapCount))
          recheckList.append(entry)
        }
      }
      const linkStates={partial:'\u4e00\u90e8\u627f\u8a8d',no_link:'未関連付け',candidate_only:'候補のみ',approved:'承認リンクあり'}
      const impactButton=action('影響範囲を表示',async()=>{
        const d=selectedDraft()
        if(!d||impactButton.disabled)return
        impactButton.disabled=true
        try{
          const q=new URLSearchParams({snapshot:snapshot.snapshotId,case:caseId,expectation:expectationId,
            draft:d.draftId,export:String(d.revision)})
          const res=await request('/api/v1/gap-drafts?'+q,{signal,headers:sessionHeaders})
          if(!res.ok)throw Error('版または原文が変わりました。修正案を開き直してください。')
          const packet=await res.json(), i=packet.impact
          if(signal.aborted||selection.value!==d.draftId)return
          const basis=i.linkBasis||{}
          const basisLabel=value=>value==='direct_anchor'?'直接影響':'推定影響(候補)'
          const list=(label,v,key)=>node('p',label+' ('+v.total+'件): '+(v.ids.join(', ')||'なし')+' · '+basisLabel(basis[key]))
          const standing=(label,s,key)=>[node('p',label+' · '+(linkStates[s.status]||s.status)+' · 未承認の要求 '+s.unapprovedRequirementCount+'件 · '+basisLabel(basis[key])),
            ...Object.entries(s.byRequirement).map(([req,state])=>node('p',req+' · '+label+' · '+(linkStates[state]||state)))]
          impactPanel.replaceChildren(node('p','影響範囲(候補・未評価) · 根拠: 共有する原文アンカー'),
            node('p','ギャップ ('+i.gapCount+'件): '+(i.gapRefs.join(', ')||'なし')+' · '+basisLabel(basis.gaps)),
            list('要求',i.requirements,'requirements'),list('検証義務',i.obligations,'obligations'),
            list('検証パターン',i.patterns,'patterns'),
            ...standing('RTL',i.rtl,'rtl'),...standing('検証',i.verification,'verification'),node('p','実行結果: 未評価'))
          const conflicts=packet.conflicts
          if(conflicts?.status==='overlap'){
            impactPanel.append(node('strong','原文範囲が重なる修正案 · '+conflicts.total+'件'))
            for(const item of conflicts.items)impactPanel.append(node('p',
              item.draftId+' · r'+item.revision+' · '+item.caseId+' / '+item.expectationId))
            if(conflicts.truncated)impactPanel.append(node('p','先頭50件を表示しています。'))
          }else if(conflicts?.status==='unknown')impactPanel.append(node('p','修正案の範囲競合は未判定です。'))
          else if(conflicts?.status==='clear')impactPanel.append(node('p','現行版の原文範囲に重複する修正案はありません。'))
          if(i.remainingWork){
            const work=i.remainingWork
            impactPanel.append(node('strong','残作業候補 · '+work.total+' 要求'))
            const rows=node('section',''), more=action('残作業の次の50件',async()=>{
              more.disabled=true
              try{
                const q=new URLSearchParams({snapshot:snapshot.snapshotId,profile:snapshot.profileId,
                  case:caseId,expectation:expectationId,draft:d.draftId,revision:String(d.revision),offset:String(offset)})
                const response=await request('/api/v1/gap-draft-work?'+q,{signal,headers:sessionHeaders})
                if(!response.ok)throw Error('版または原文が変わりました。影響範囲を開き直してください。')
                const page=await response.json()
                if(signal.aborted||selection.value!==d.draftId)return
                if(page.offset!==offset||page.revision!==d.revision||page.snapshotId!==snapshot.snapshotId)
                  throw Error('影響範囲の版が変わりました。')
                renderWork(page.items)
                offset=page.nextOffset
                more.hidden=offset===null
              }catch(error){if(!signal.aborted)status.textContent=error.message}
              finally{more.disabled=false}
            })
            let offset=work.items.length
            const renderWork=items=>{
              for(const item of items){
                const actionLabel=value=>value==='review_existing_link'?'既存リンクを再確認':'リンクを確認・追加'
                rows.append(node('p',item.requirementId+' · 仕様候補レビュー · RTL: '+actionLabel(item.rtl)
                  +' · 検証: '+actionLabel(item.verification)+' · 義務: '+(item.obligations.join(', ')||'未登録')
                  +' · パタン: '+(item.patterns.join(', ')||'未登録')+' · 実行未評価'))
                for(const [id,state] of Object.entries(item.obligationWork||{})){
                  rows.append(node('p',id+' · RTL: '+(linkStates[state.rtl]||state.rtl)
                    +' · 検証: '+(linkStates[state.verification]||state.verification)
                    +' · パタン: '+(state.patternIds.join(', ')||'未登録')))
                }
                for(const [collection,count] of [['obligations',item.obligationCount],['patterns',item.patternCount]]){
                  if(count<=50)continue
                  let nestedOffset=50
                  const nested=node('section','')
                  const next=action((collection==='obligations'?'義務':'パタン')+'の続きを表示',async()=>{
                    next.disabled=true
                    try{
                      const q=new URLSearchParams({snapshot:snapshot.snapshotId,profile:snapshot.profileId,
                        case:caseId,expectation:expectationId,draft:d.draftId,revision:String(d.revision),
                        requirement:item.requirementId,collection,offset:String(nestedOffset)})
                      const response=await request('/api/v1/gap-draft-work?'+q,{signal,headers:sessionHeaders})
                      if(!response.ok)throw Error('影響範囲の版が変わりました。')
                      const page=await response.json()
                      if(signal.aborted||selection.value!==d.draftId)return
                      if(page.offset!==nestedOffset||page.revision!==d.revision)throw Error('影響範囲の版が変わりました。')
                      for(const entry of page.items){
                        nested.append(node('p',entry.id+(entry.work?' · RTL: '+(linkStates[entry.work.rtl]||entry.work.rtl)
                          +' · 検証: '+(linkStates[entry.work.verification]||entry.work.verification):'')))
                      }
                      nestedOffset=page.nextOffset
                      next.hidden=nestedOffset===null
                    }catch(error){if(!signal.aborted)status.textContent=error.message}
                    finally{next.disabled=false}
                  })
                  next.type='button';rows.append(nested,next)
                }
              }
            }
            renderWork(work.items)
            more.type='button';more.hidden=offset>=work.total
            impactPanel.append(rows,more)
          }
        }catch(error){if(!signal.aborted)status.textContent=error.message}
        finally{impactButton.disabled=false}
      })
      impactButton.type='button'
      const recheckButton=action('再確認を記録',async()=>{
        const d=selectedDraft()
        if(!d||recheckButton.disabled||!recheckReason.value.trim())return
        recheckButton.disabled=true
        try{
          const fields={caseId,expectationId,draftId:d.draftId,expectedRevision:d.revision,
            expectedSnapshotId:ctx.snapshotId,profileId:ctx.profileId,reason:recheckReason.value}
          const signature=JSON.stringify(fields)
          if(!recheckPending||recheckPending.signature!==signature)recheckPending={signature,id:crypto.randomUUID().replaceAll('-','')}
          const res=await request('/api/v1/gap-draft-rechecks',{method:'POST',headers:{'Content-Type':'application/json',
            ...sessionHeaders,'X-SAEL-Confirm':'yes'},body:JSON.stringify({...fields,requestId:recheckPending.id})})
          if(!res.ok)throw Error('再確認を記録できませんでした。同じ内容で再送できます。')
          const record=await res.json();recheckPending=null
          status.textContent=record.recheckId+' を記録しました('+(record.outcome==='current'?'現行':'旧版')+')。ギャップは解消されません。'
          const list=await request('/api/v1/gap-drafts?'+new URLSearchParams({snapshot:snapshot.snapshotId,case:caseId,
            expectation:expectationId,draft:d.draftId,rechecks:'1'}),{signal,headers:sessionHeaders})
          if(list.ok&&!signal.aborted&&selection.value===d.draftId)renderRechecks((await list.json()).rechecks)
        }catch(error){if(!signal.aborted)status.textContent=error.message}
        finally{recheckButton.disabled=false}
      })
      recheckButton.type='button'
      let recheckPending=null
      function updateExport(){
        const d=drafts.find(item=>item.draftId===selection.value)
        exportButton.disabled=!d||d.snapshotId!==ctx.snapshotId||d.profileId!==ctx.profileId||
          d.previewDigest!==ctx.previewDigest||replacement.value!==d.replacement||reason.value.trim()!==d.reason
        bundleButton.disabled=exportButton.disabled
      }
      replacement.addEventListener('input',updateExport);reason.addEventListener('input',updateExport)
      const label=(text,control)=>{const l=node('label',text);l.append(control);return l}
      const proposalInputs=Object.fromEntries(['condition','expectation','timing','exception','affectedCases'].map(key=>{
        const input=document.createElement('input');input.type='text';input.maxLength=2000;return [key,input]}))
      const proposalPanel=node('fieldset','');proposalPanel.append(node('legend','修正案の項目(空欄はTBD)'),
        label('追加条件',proposalInputs.condition),label('期待',proposalInputs.expectation),
        label('時点',proposalInputs.timing),label('例外',proposalInputs.exception),
        label('影響case(カンマ区切り)',proposalInputs.affectedCases))
      const submit=node('button','修正案を保存');submit.type='submit'
      replacement.value=anchor.text;replacement.maxLength=16384;reason.maxLength=2000;reason.required=true
      selection.onchange=()=>{
        const d=drafts.find(item=>item.draftId===selection.value)
        historyPanel.replaceChildren();historyDraft=null;historyCursor=null
        historyButton.disabled=!d;historyButton.textContent='修正案の履歴を表示'
        const stale=!!d&&(d.snapshotId!==ctx.snapshotId||d.previewDigest!==ctx.previewDigest)
        rebasePanel.hidden=!stale;acknowledge.checked=false;oldText.textContent=stale?d.anchor.text:''
        replacement.value=d?.replacement??anchor.text;reason.value=stale?'':d?.reason??''
        for(const key of Object.keys(proposalInputs)){
          const value=stale||!d?.proposal?'':d.proposal[key]
          proposalInputs[key].value=Array.isArray(value)?value.filter(c=>c!=='TBD').join(', '):value==='TBD'?'':value}
        impactPanel.replaceChildren();recheckList.replaceChildren();recheckPending=null
        if(d)request('/api/v1/gap-drafts?'+new URLSearchParams({snapshot:snapshot.snapshotId,case:caseId,
          expectation:expectationId,draft:d.draftId,rechecks:'1'}),{signal,headers:sessionHeaders})
          .then(r=>r.ok?r.json():null).then(data=>{if(data&&!signal.aborted&&selection.value===d.draftId)renderRechecks(data.rechecks)})
          .catch(()=>{})
        updateExport()
      }
      let pending=null, busy=false
      form.onsubmit=async event=>{
        event.preventDefault()
        if(busy||!reason.value.trim()||replacement.value===anchor.text)return
        const d=drafts.find(item=>item.draftId===selection.value)
        const stale=!!d&&(d.snapshotId!==ctx.snapshotId||d.previewDigest!==ctx.previewDigest)
        if(stale&&!acknowledge.checked){status.textContent='旧版と現行原文の確認が必要です。';return}
        const fields={expectedSnapshotId:ctx.snapshotId,profileId:ctx.profileId,previewDigest:ctx.previewDigest,
          caseId,expectationId,anchorId,draftId:d?.draftId||null,expectedRevision:d?.revision||0,
          replacement:replacement.value,reason:reason.value,...(stale?{rebase:true}:{}),
          proposal:{condition:proposalInputs.condition.value.trim(),expectation:proposalInputs.expectation.value.trim(),
            timing:proposalInputs.timing.value.trim(),exception:proposalInputs.exception.value.trim(),
            affectedCases:proposalInputs.affectedCases.value.split(',').map(s=>s.trim()).filter(Boolean)}}
        const signature=JSON.stringify(fields)
        if(!pending||pending.signature!==signature)pending={signature,id:crypto.randomUUID().replaceAll('-','')}
        busy=true;submit.disabled=true
        try{
          const res=await request('/api/v1/gap-drafts',{method:'POST',headers:{'Content-Type':'application/json',
            'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify({...fields,requestId:pending.id})})
          if(res.status===409){status.textContent='版競合です。入力を保持しています。候補を開き直してください。';return}
          if(!res.ok)throw Error('修正案を保存できませんでした。')
          const saved=await res.json();pending=null
          status.textContent=saved.draftId+' · r'+saved.revision+' を保存しました。原文は未変更です。'
          drafts.splice(0,drafts.length,...drafts.filter(x=>x.draftId!==saved.draftId),saved)
          let option=Array.from(selection.options).find(o=>o.value===saved.draftId)
          if(!option){option=document.createElement('option');option.value=saved.draftId;selection.append(option)}
          option.textContent=saved.draftId+' · r'+saved.revision;selection.value=saved.draftId
          rebasePanel.hidden=true;acknowledge.checked=false;impactPanel.replaceChildren();recheckPending=null
          historyPanel.replaceChildren();historyDraft=null;historyCursor=null
          historyButton.disabled=false;historyButton.textContent='修正案の履歴を表示'
          updateExport()
        }catch(error){status.textContent=error.message+' 同じ内容で再送できます。'}
        finally{busy=false;submit.disabled=false}
      }
      updateExport()
      form.append(label('修正案',selection),more,historyButton,historyPanel,node('p','原文 · '+anchorId),original,
        rebasePanel,label('修正後の原文案',replacement),label('理由',reason),proposalPanel,submit,exportButton,bundleButton,
        impactButton,impactPanel,label('再確認の理由',recheckReason),recheckButton,recheckList,status)
      panel.replaceChildren(node('strong','仕様修正案の下書き'),form)
    }catch(error){if(!signal.aborted)panel.replaceChildren(node('p',error.message))}
  }
  let timelineZoom=56
  async function detail(id,start=0,focusStep=null,restore=null,restoreDigest=null){
    const signal=begin();el('timeline').replaceChildren();el('detail').replaceChildren()
    try{
      const data=await get({case:id,start:String(start),size:'50'},signal), c=data.case, out=el('timeline')
      if(restoreDigest&&data.previewDigest!==restoreDigest)throw Error('候補の版が変わりました。開き直してください。')
      caseResume={id,start,expectation:null}
      out.append(node('h3',c.id+' · '+c.title),node('p','初期条件 · '+c.initial))
      const caseIndex=caseList?.ids.indexOf(id)??-1
      function caseNavigation(){
        if(caseIndex<0)return null
        const nav=node('nav',''),prev=action('前の動作候補',()=>adjacentCase(id,-1))
        const next=action('次の動作候補',()=>adjacentCase(id,1))
        prev.disabled=caseIndex===0&&caseList.start===0
        next.disabled=caseIndex===caseList.ids.length-1&&caseList.next==null
        nav.append(prev,node('small',(caseList.start+caseIndex+1)+' / '+caseList.total),next)
        return nav
      }
      const topNavigation=caseNavigation()
      if(topNavigation)out.append(topNavigation)
      if(c.status){
        const evidence=node('details',''), spec=c.status.specification||{}, plan=c.status.plan||{}, run=c.status.execution||{}
        evidence.append(node('summary','仕様・計画・実行の根拠'),
          node('p','仕様 · '+(spec.state==='gap'?'不足候補: '+(spec.codes||[]).join(', '):'記載あり')),
          node('p','計画 · '+(planLabels[plan.state]||plan.state||'未確認')+
            ' · 要求: '+((plan.requirementIds||[]).join(', ')||'なし')),
          node('p','実行 · '+(executionLabels[run.state]||run.state||'未確認')+
            ' · 旧版パタン: '+((run.stalePatternIds||[]).join(', ')||'なし')),
          node('small','仕様の不足、計画の承認、実行結果はそれぞれ独立しています。'))
        const nav=caseEvidenceNavigation(c,data)
        for(const {ref,anchor} of nav.sources)sourceExcerpt(evidence,ref,anchor,signal)
        for(const link of nav.links){
          if(link.span&&link.artifact)evidence.append(action(link.requirementId+' · '+link.artifactKind+
            ' · '+linkReviewLabel(link.reviewState)+' · '+link.artifact+' L'+link.span.startLine,
            ()=>jump(link.artifact,link.span,[link.requirementId])))
        }
        for(const link of nav.patterns)evidence.append(action(link.patternId+
          (link.checkpointId?' / '+link.checkpointId:'')+' · '+linkReviewLabel(link.reviewState)+' · 検証パタンへ',
          ()=>{offerCaseReturn();dialog.close();openPattern(link.patternId,link.requirementId)}))
        for(const run of nav.runs){
          const label=run.runId+' · '+run.patternId+' / '+run.checkpointId+' · '+run.freshness+' · '+run.status
          evidence.append(run.jump?action(label+' · 証跡へ',()=>jump(run.jump.artifact,run.jump.span,[run.requirementId])):node('p',label+' · 移動先なし'))
        }
        if(!nav.sources.length&&!nav.links.length&&!nav.patterns.length&&!nav.runs.length)
          evidence.append(node('p','対応する根拠は未登録です。'))
        out.append(evidence)
      }
      if(recordSource(sourceKind)){
        const context=node('details','')
        context.append(node('summary','登録された初期条件・資源'))
        for(const condition of c.initialConditions||[]){
          const item=node('section','')
          item.append(node('p',condition.id+' · '+condition.domainRef+' · '+condition.phase+' · '+condition.predicateText))
          basisLinks(item,condition.sourceAnchorRefs)
          context.append(item)
        }
        for(const binding of c.resourceBindings||[])
          context.append(node('p',binding.label+' · '+binding.resourceRef+' · '+JSON.stringify(binding.coordinates)))
        out.append(context)
      }
      out.append(action('動作・時間関係の候補を編集',()=>editCase(id)))
      const lifecycle=lifecycleSection(c.lifecycle);if(lifecycle)out.append(lifecycle)
      const relations=node('details','')
      relations.append(node('summary','時間関係・資源関係'))
      function occurrenceButton(key){
        const occurrence=comparison.occurrences.get(key)
        if(!occurrence)return node('span',key+' · 未解決')
        const label=[occurrence.operationId,occurrence.phaseId,'E'+occurrence.edge,
          occurrence.transactionRef,occurrence.transactionLabel,occurrence.resourceLabel].filter(Boolean).join(' · ')
        return action(key+' · '+label+(c.steps.some(s=>s.id===occurrence.stepRef)?'':' · 別ページ'),()=>{
          const page=Math.floor(occurrence.stepIndex/50)*50
          if(page!==start)detail(id,page,occurrence.stepRef)
          else{
            const heading=[...table.querySelectorAll('[data-step]')].find(n=>n.dataset.step===occurrence.stepRef)
            heading?.focus();heading?.scrollIntoView({block:'nearest',inline:'nearest'})
          }
        })
      }
      const comparison=occurrenceComparisonData(c)
      for(const relation of c.relations){
        const row=node('p',relationLabels[relation.kind]||relation.kind)
        row.append(' ',occurrenceButton(relation.from),' → ',occurrenceButton(relation.to))
        if(relation.fromEnd)row.append(' · 終端 ',occurrenceButton(relation.fromEnd))
        if(relation.toEnd)row.append(' / ',occurrenceButton(relation.toEnd))
        if(relation.minOffset!==undefined)row.append(' · offset '+relation.minOffset+'–'+relation.maxOffset)
        relations.append(row)
      }
      for(const relation of c.resourceRelations)
        relations.append(node('p',relation.leftLabel+' / '+relation.rightLabel+' · '+relation.kind))
      if(c.relations.length||c.resourceRelations.length)out.append(relations)
      if(comparison.occurrences.size>1){
        const panel=node('details',''), heading=node('summary','動作ペアの時刻・transaction・資源を比較')
        const left=node('select',''),right=node('select',''),result=node('div','')
        result.dataset.pairResult=''
        left.setAttribute('aria-label','動作ペア A');right.setAttribute('aria-label','動作ペア B')
        for(const occurrence of comparison.occurrences.values()){
          const label=[occurrence.id,occurrence.operationId,occurrence.phaseId,
            occurrence.transactionLabel??occurrence.transactionRef??'transaction 未指定'].join(' · ')
          for(const select of [left,right]){
            const option=node('option',label);option.value=occurrence.id;select.append(option)
          }
        }
        right.selectedIndex=1
        if(restore?.pair&&comparison.occurrences.has(restore.pair[0])&&comparison.occurrences.has(restore.pair[1])){
          left.value=restore.pair[0];right.value=restore.pair[1]
        }
        panel.open=!!restore?.pairOpen
        caseResume.pairState=()=>({pair:[left.value,right.value],pairOpen:panel.open})
        const {steps,occurrences}=comparison
        const endpoints=node('p','')
        const labels={same_edge:'同一edge',before:'Aが先',after:'Bが先',same:'同一',distinct:'別',
          cross_domain_unexpanded:'別domain・時刻未展開',unknown:'不明',unbound:'未指定'}
        function update(){
          const pair=compareOccurrencePair(occurrences.get(left.value),occurrences.get(right.value),steps,c.resourceRelations,
            c.resourceIdentity,c.distinctResourcePairs)
          endpoints.replaceChildren()
          if(pair)endpoints.append(occurrenceButton(left.value),' / ',occurrenceButton(right.value))
          result.textContent=pair?'時刻 '+labels[pair.timing]+' · transaction '+labels[pair.transaction]+
            +' · sampling '+(labels[pair.sampleOrder]||'不明')+' · 資源 '+labels[pair.resource]:'異なる動作を選択してください。'
          if(!pair)return
          const a=steps.get(occurrences.get(left.value).stepRef),b=steps.get(occurrences.get(right.value).stepRef)
          if(a?.domainRef&&a.domainRef===b?.domainRef&&Number.isSafeInteger(a.edge)&&Number.isSafeInteger(b.edge))
            result.append(' · edge 差 '+(b.edge-a.edge)+'（E'+a.edge+' → E'+b.edge+'）')
          const registered=c.relations.filter(r=>(r.from===left.value&&r.to===right.value)||(r.from===right.value&&r.to===left.value))
          if(!registered.length){result.append(' · 登録された時間関係なし');return}
          for(const relation of registered){
            const geometry=evaluateTemporalGeometry(relation,c.relatedOccurrences)
            const row=node('section',''), states={satisfied:'幾何条件を満たす',violated:'幾何条件に不一致',unknown:'時刻関係は未判定'}
            row.append(node('strong',relationLabels[relation.kind]+' · '+relation.from+' → '+relation.to+' · '+relation.domainRef),
              node('p',states[geometry.status]+' · '+geometry.reason+' · 動作の意味・実行は未確認'))
            const interval=geometry.intervals.map(([begin,end])=>'E'+begin+'–E'+end).join(' / ')
            if(interval)row.append(node('p','登録端点（両端を含む） · '+interval))
            if(relation.minOffset!==undefined)row.append(node('p','許容 offset · '+relation.minOffset+'–'+relation.maxOffset))
            for(const key of ['from','fromEnd','to','toEnd'])if(relation[key])row.append(occurrenceButton(relation[key]))
            if(relation.sourceAnchorRefs?.length)basisLinks(row,relation.sourceAnchorRefs)
            else row.append(node('p','関係の原文根拠は未登録です。'))
            result.append(row)
          }
        }
        left.onchange=right.onchange=update;update();panel.append(heading,left,right,result,endpoints)
        if(comparison.occurrences.size>2)panel.append(node('p','表示範囲と登録済み関係の端点から2動作を比較します。3動作以上の組合せは未展開です。'))
        out.append(panel)
      }
      const table=node('table',''), header=node('tr',''),phaseRow=node('tr','')
      table.className='timing-grid'
      const grid=timelineGrid(c),phaseLabels={input:'入力刺激',pre:'pre',sample:'sample',post:'post'}
      if(grid.unplacedOccurrences.length)out.append(node('p','観測時点未登録の動作 · '+grid.unplacedOccurrences.map(o=>o.operationId+' / '+o.phaseId+' @ '+o.stepRef).join('、')))
      const observationGroups=new Map()
      const observationKey=e=>JSON.stringify([e.stepRef,e.phase,e.observable])
      for(const e of c.expectations){
        const key=observationKey(e)
        if(!observationGroups.has(key))observationGroups.set(key,[])
        observationGroups.get(key).push(e)
      }
      let selectedExpectation=null
      const selectionBar=node('p','期待を選択してください。')
      selectionBar.setAttribute('role','status')
      selectionBar.style.cssText='position:sticky;top:0;background:Canvas;color:CanvasText;z-index:2;border:1px solid GrayText;padding:.5rem'
      const corner=node('th','信号 / 動作');corner.rowSpan=2;header.append(corner)
      for(const [i,step] of grid.steps.entries()){
        const boundary=grid.boundaries.get(i)
        if(boundary){
          const divider=node('th','別 clock domain · 時刻比較不可')
          divider.rowSpan=2;divider.className='timing-gap';header.append(divider)
        }
        const gap=grid.gaps.get(i)
        if(gap){
          const omitted=node('th','E'+gap.first+'–E'+gap.last+' · 記録なし')
          omitted.rowSpan=2;omitted.className='timing-gap';header.append(omitted)
        }
        const edge=node('th','E'+step.edge+' · '+step.domainRef)
        edge.colSpan=4;edge.tabIndex=-1;edge.dataset.step=step.id;header.append(edge)
        for(const phase of grid.columns)phaseRow.append(node('th',phaseLabels[phase]))
      }
      const head=document.createElement('thead'),body=document.createElement('tbody')
      head.append(header,phaseRow);table.append(head,body)
      if(focusStep)requestAnimationFrame(()=>{
        if(signal.aborted)return
        const heading=[...table.querySelectorAll('[data-step]')].find(n=>n.dataset.step===focusStep)
        heading?.focus();heading?.scrollIntoView({block:'nearest',inline:'nearest'})
      })
      function inspect(e){
        selectedExpectation=e.id
        caseResume.expectation=e.id
        const rowIndex=expectationRows.get(e.id)??-1
        const laneIndex=expectationLanes.get(e.id)??-1
        const moveRow=rowIndex>=0&&rowPage!==Math.floor(rowIndex/40)
        const moveWave=laneIndex>=0&&wavePage!==Math.floor(laneIndex/24)
        if(moveRow)rowPage=Math.floor(rowIndex/40)
        if(moveWave)wavePage=Math.floor(laneIndex/24)
        if(moveRow)showRows()
        else if(moveWave)showWaves()
        for(const control of out.querySelectorAll('[data-expectation]')){
          control.setAttribute('aria-pressed',String(control.dataset.expectation===e.id))
        }
        const panel=el('detail')
        const step=grid.steps.find(item=>item.id===e.stepRef)
        selectionBar.textContent=e.id+' · '+e.observable+' · '+e.phase+' · '+expectationValueLabel(e.value)+
          ' · '+(step?.domainRef??'clock domain 不明')+' / edge '+(step?.edge??'不明')
        panel.replaceChildren(node('strong',e.observable+' · '+e.phase+' · '+expectationValueLabel(e.value)),
          node('p','観測点 '+e.stepRef+' · edge '+(step?.edge??'不明')+' · clock domain '+(step?.domainRef??'不明')))
        for(const finding of expectationFindings(data.diagnostics,e.id))panel.append(node('p',finding))
        if(e.value==null||(typeof e.value==='string'&&!e.value.trim()))
          panel.append(node('p','未定義候補 · 期待値は未記載です。0として扱いません。'))
        const alternatives=observationGroups.get(observationKey(e))||[]
        if(alternatives.length>1){
          const comparison=node('section','')
          comparison.dataset.expectationComparison=''
          comparison.append(node('strong','同じ観測点の期待候補 · '+alternatives.length+' 件'),
            node('p','候補を個別に確認してください。優先順位や採用値は自動決定しません。'))
          for(const candidate of alternatives){
            const choose=action(candidate.id+' · '+expectationValueLabel(candidate.value)+' · 根拠を確認',()=>inspect(candidate))
            choose.setAttribute('aria-pressed',String(candidate.id===e.id))
            comparison.append(choose)
          }
          panel.append(comparison)
        }
        if(!e.sourceAnchorRefs.length)panel.append(node('p','仕様根拠は未登録です。期待値を RTL から補完しません。'))
        basisLinks(panel,e.sourceAnchorRefs,e.id)
        const refs=e.sourceAnchorRefs.filter(ref=>data.anchors[ref])
        if(!recordSource(sourceKind)&&!el('draft-view').checked&&refs.length){
          panel.append(action('この期待から検証パタン Draft を作成',async()=>{
            try{
              const opened=await openPatternFromCase({caseId:c.id,expectationId:e.id,sourceRefs:refs,
                observation:e.observable+' · '+e.phase+' · '+expectationValueLabel(e.value)})
              if(opened)dialog.close()
            }catch(error){status.textContent=error.message}
          }))
        }
      }
      function basisLinks(panel,refs,expectationId){
        for(const ref of refs){
          const a=data.anchors[ref]
          if(a)sourceExcerpt(panel,ref,a,signal)
          else panel.append(node('p',ref+' · 根拠未解決'))
          if(a&&expectationId&&!recordSource(sourceKind)&&!el('draft-view').checked)panel.append(action(ref+' · 修正案を編集',()=>editDraft(id,expectationId,ref,data.previewDigest)))
          relatedSourceLinks(panel,ref,data)
        }
      }
      function inspectCell(row,label){
        selectedExpectation=null
        caseResume.expectation=null
        selectionBar.textContent=row.label+' · '+label+' · 入力刺激または動作'
        for(const control of out.querySelectorAll('[data-expectation]'))control.setAttribute('aria-pressed','false')
        const panel=el('detail')
        panel.replaceChildren(node('strong',row.label+' · '+label),
          node('p','この入力刺激・動作セルには固有の仕様根拠が登録されていません。'))
        // Other expectations are not evidence for this cell.

      }
      const findings=interactionFindingView(data.diagnostics,[...c.expectations,...(data.diagnosticObservations||[])],inspect)
      if(findings)out.append(findings)
      if(data.opcNotDerived){
        const opc=node('details','');opc.append(node('summary','OPC 追加診断（候補・未承認）'))
        for(const line of opcDiagnosticLines(data.opcDiagnostics||[],data.opcNotDerived))opc.append(node('p',line))
        out.append(opc)
      }
      const waveBox=node('details',''),waveControls=node('nav',''),waveScroll=node('div','')
      waveBox.className='timing-waves';waveBox.open=true
      waveScroll.className='timing-wave-scroll'
      waveBox.append(node('summary','二値の候補波形'),node('p','離散値の表示です。実測波形ではありません。'),
        waveControls,waveScroll)
      let wavePage=0
      function showWaves(){
        const lanes=matchingWaves,pageSize=24
        const scrollLeft=waveScroll.scrollLeft
        waveControls.replaceChildren();waveScroll.replaceChildren()
        if(!lanes.length){waveScroll.append(node('p','二値の記録はありません。'));return}
        const prev=action('前の波形',()=>{wavePage--;showWaves()})
        const next=action('次の波形',()=>{wavePage++;showWaves()})
        prev.disabled=wavePage===0;next.disabled=(wavePage+1)*pageSize>=lanes.length
        waveControls.append(prev,node('small',(wavePage*pageSize+1)+'–'+Math.min((wavePage+1)*pageSize,lanes.length)+' / '+lanes.length),next)
        for(const [label,delta] of [['縮小',-14],['拡大',14]]){
          const zoom=action(label,()=>{
            const before=timelineZoom,position=waveScroll.scrollLeft
            timelineZoom=Math.max(42,Math.min(168,timelineZoom+delta));showWaves()
            waveScroll.scrollLeft=Math.max(0,position*timelineZoom/before)
          })
          zoom.disabled=delta<0?timelineZoom<=42:timelineZoom>=168
          waveControls.append(zoom)
        }
        waveControls.append(node('small',Math.round(timelineZoom/56*100)+'%'))
        const ns='http://www.w3.org/2000/svg'
        function shape(tag,attrs,text){
          const el=document.createElementNS(ns,tag)
          for(const [key,value] of Object.entries(attrs))el.setAttribute(key,value)
          if(text!==undefined)el.textContent=text
          return el
        }
        const positions=[]
        let xCursor=180
        for(let i=0;i<grid.steps.length;i++){
          if(grid.gaps.has(i)||grid.boundaries.has(i))xCursor+=40
          positions.push(xCursor);xCursor+=timelineZoom
        }
        const width=xCursor,visible=lanes.slice(wavePage*pageSize,(wavePage+1)*pageSize)
        const svg=shape('svg',{width,height:28+visible.length*34,role:'group','aria-label':'二値の候補波形'})
        for(const [i,step] of grid.steps.entries()){
          const x=positions[i],gap=grid.gaps.get(i),boundary=grid.boundaries.get(i)
          if(boundary){
            const marker=shape('text',{x:x-36,y:17},'∥')
            marker.append(shape('title',{},boundary.from+' / '+boundary.to+' · 時刻比較不可'));svg.append(marker)
          }
          if(gap){
            const marker=shape('text',{x:x-36,y:17},'…')
            marker.append(shape('title',{},'E'+gap.first+'–E'+gap.last+' · 記録なし'))
            svg.append(marker)
          }
          svg.append(shape('path',{d:'M'+x+' 24 V'+(28+visible.length*34),class:'wave-grid-line'}),
            shape('text',{x:x+5,y:17},'E'+step.edge))
        }
        for(const [i,lane] of visible.entries()){
          const top=28+i*34, high=top+6,low=top+25
          const label=(lane.kind==='input'?'入力':'期待')+' · '+lane.label+' · '+lane.phase+(grid.domains.length>1?' · '+lane.domain:'')
          const title=shape('text',{x:4,y:top+17},label.length>22?label.slice(0,21)+'…':label)
          title.append(shape('title',{},label));svg.append(title)
          for(const point of lane.points){
            const x=positions[point.index],y=point.level?high:low
            const group=shape('g',{})
            group.append(shape('path',{d:'M'+(x+5)+' '+y+' H'+(x+timelineZoom-5),class:'wave-sample'}))
            if(point.expectation){
              group.setAttribute('tabindex','0');group.setAttribute('role','button')
              group.dataset.expectation=point.expectation.id
              group.dataset.row=String(i);group.dataset.col=String(point.index)
              group.setAttribute('aria-pressed',String(selectedExpectation===point.expectation.id))
              group.setAttribute('aria-label',label+' E'+point.edge+' = '+point.level)
              const select=()=>inspect(point.expectation)
              group.addEventListener('click',select)
              group.addEventListener('keydown',event=>{
                if(event.key==='Enter'||event.key===' '){event.preventDefault();select()}
              })
              group.append(shape('rect',{x:x+3,y:top,width:timelineZoom-6,height:32,class:'wave-hit'}))
            }
            svg.append(group)
          }
        }
        waveScroll.append(svg)
        waveScroll.scrollLeft=scrollLeft
        timingFocus(waveScroll,[...svg.querySelectorAll('[data-expectation]')],el=>({
          row:Number(el.dataset.row),col:Number(el.dataset.col)}),selectedExpectation)
      }
      function renderRow(row){
        const tr=node('tr',''),label={input:'入力刺激',operation:'動作',expectation:'仕様上の期待'}[row.kind]
        tr.append(node('th',label+' · '+row.label+(grid.domains.length>1?' · '+row.domain:'')))
        for(let column=0;column<grid.steps.length*4;column++){
          if(column%4===0&&grid.boundaries.has(column/4)){
            const divider=node('td','∥');divider.className='timing-gap';divider.title='別 clock domain · 時刻比較不可';tr.append(divider)
          }
          if(column%4===0&&grid.gaps.has(column/4)){
            const gap=node('td','…');gap.className='timing-gap';gap.title='この edge 範囲の記録なし';tr.append(gap)
          }
          const values=row.cells.get(column)||[]
          const td=node('td','')
          if(!values.length){td.textContent='—';td.className='timing-empty';td.title='記録なし'}
          for(const item of values){
            if(item.expectation){
              const findings=expectationFindings(data.diagnostics,item.expectation.id)
              const b=action(expectationValueLabel(item.value)+(findings.length?' · '+findings.join(' / '):''),()=>{
                inspect(item.expectation)
              })
              b.dataset.expectation=item.expectation.id
              b.dataset.stepRef=item.expectation.stepRef
              b.dataset.phase=item.expectation.phase
              b.dataset.observable=item.expectation.observable
              b.setAttribute('aria-pressed',String(selectedExpectation===item.expectation.id))
              b.setAttribute('aria-label',row.label+' = '+expectationValueLabel(item.value)+' · '+item.expectation.phase)
              td.append(b)
            }else{
              const step=grid.steps[Math.floor(column/4)]
              const b=action(item.value,()=>inspectCell(row,label+' · E'+step.edge+' · '+phaseLabels[grid.columns[column%4]]))
              b.dataset.cell=row.kind
              b.setAttribute('aria-label',row.label+' = '+item.value+' · '+label)
              td.append(b)
            }
          }
          tr.append(td)
        }
        body.append(tr)
      }
      const controls=node('nav',''), search=document.createElement('input'), count=node('small','')
      search.type='search';search.placeholder='信号・動作を検索';search.setAttribute('aria-label','時系列の信号を検索')
      let rowPage=0,matching=grid.rows
      let matchingWaves=[],expectationRows=new Map(),expectationLanes=new Map()
      function indexMatching(){
        matchingWaves=timelineWaves(grid,matching)
        expectationRows=new Map();expectationLanes=new Map()
        matching.forEach((row,index)=>{for(const items of row.cells.values())for(const item of items)
          if(item.expectation&&!expectationRows.has(item.expectation.id))expectationRows.set(item.expectation.id,index)})
        matchingWaves.forEach((lane,index)=>{for(const point of lane.points)
          if(point.expectation&&!expectationLanes.has(point.expectation.id))expectationLanes.set(point.expectation.id,index)})
      }
      indexMatching()
      const pairState=caseResume.pairState
      caseResume.capture=()=>({...pairState?.(),search:search.value,rowPage,wavePage})
      if(restore?.search){
        search.value=restore.search
        matching=grid.rows.filter(row=>row.label.toLocaleLowerCase().includes(search.value.toLocaleLowerCase()))
        indexMatching()
      }
      if(restore){
        rowPage=Math.min(restore.rowPage||0,Math.max(0,Math.ceil(matching.length/40)-1))
        wavePage=Math.min(restore.wavePage||0,Math.max(0,Math.ceil(matchingWaves.length/24)-1))
      }
      const previous=action('前の信号',()=>{rowPage--;showRows()})
      const next=action('次の信号',()=>{rowPage++;showRows()})
      function showRows(){
        body.replaceChildren()
        matching.slice(rowPage*40,(rowPage+1)*40).forEach(renderRow)
        timingFocus(body,[...body.querySelectorAll('[data-expectation]')],el=>({
          row:el.closest('tr').sectionRowIndex,
          col:el.closest('td').cellIndex*1000+[...el.parentElement.children].indexOf(el)}),selectedExpectation)
        count.textContent=matching.length?(rowPage*40+1)+'–'+Math.min((rowPage+1)*40,matching.length)+' / '+matching.length:'0 件'
        previous.disabled=rowPage===0;next.disabled=(rowPage+1)*40>=matching.length
        showWaves()
      }
      search.oninput=()=>{
        const term=search.value.toLocaleLowerCase()
        matching=grid.rows.filter(row=>row.label.toLocaleLowerCase().includes(term))
        indexMatching()
        rowPage=0;wavePage=0;showRows()
      }
      controls.append(search,previous,count,next);out.append(controls,waveBox)
      showRows()
      out.append(selectionBar,table)
      if(restore?.expectation){
        const restored=c.expectations.find(e=>e.id===restore.expectation)
        if(restored)inspect(restored)
        else status.textContent='選択した期待はこの範囲にありません。'
      }
      if(start)out.append(action('前の edge',()=>detail(id,Math.max(0,start-50),null,caseResume?.capture?.())))
      if(data.nextStep!==null)out.append(action('次の edge',()=>detail(id,data.nextStep,null,caseResume?.capture?.())))
      const bottomNavigation=caseNavigation()
      if(bottomNavigation)out.append(bottomNavigation)
    }catch(error){fail(error,signal)}
  }
  el('up').onclick=()=>{row=Math.max(0,row-size);selectedPair=null;matrix()}
  el('down').onclick=()=>{row+=size;selectedPair=null;matrix()}
  el('left').onclick=()=>{col=Math.max(0,col-size);selectedPair=null;matrix()}
  el('right').onclick=()=>{col+=size;selectedPair=null;matrix()}
  el('close').onclick=()=>dialog.close()
  dialog.addEventListener('close',()=>{controller?.abort();gapController?.abort();exportController?.abort();draftRequest.cancel();editRequest.cancel()
    reportTicket++;reportArea.replaceChildren();reportFile.value=''})
  el('draft-view').onchange=async()=>{
    const signal=draftRequest.begin()
    if(el('draft-view').checked){
      try{
        const response=await request((recordMode?'/api/v1/interaction-record-draft?':'/api/v1/interaction-draft?')+
          new URLSearchParams({snapshot:snapshot.snapshotId}),{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
        if(!response.ok)throw Error('保存候補を取得できません。')
        const context=await response.json()
        if(!draftRequest.isCurrent(signal)||!dialog.open)return
        if(!context.revision||context.stale)throw Error('現行版の保存候補がありません。')
        draftRevision=context.revision
      }catch(error){if(!draftRequest.isCurrent(signal))return
        el('draft-view').checked=false;status.textContent=error.message;return}
    }
    el('gaplist').hidden=el('draft-view').checked
    digest=null;selectedPair=null;row=col=0;matrix()
    if(!el('draft-view').checked)gapList(null)
  }
  button.onclick=()=>{
    returnToGap?.remove();returnToGap=null
    returnToCase?.remove();returnToCase=null;caseResume=null
    if(gapPos.resume){
      gapPos.resume=false;dialog.showModal()
      matrix().then(()=>gapList(gapPos.group,gapPos.start,gapPos.id));return
    }
    gapPos.group=null;gapPos.start=0;gapPos.id=null;gapPos.view=null;gapPos.code='';gapPos.q='';restoreExcerpts.clear();restoreSourceFocus=null
    if(takeCombinationResume(button)){dialog.showModal();matrix();gapList(null);return}
    row=col=0;kind='same_edge';digest=null;evidenceContext=null;sourceKind='candidate';recordMode=false;selectedPair=null;draftRevision=null
    el('draft-view').checked=false;el('gaplist').hidden=false;dialog.showModal();matrix();gapList(null)
  }
  return {openCase(id){
    if(typeof id!=='string'||!/^[A-Z][A-Z0-9_-]*$/.test(id))throw Error('case ID が無効です。')
    if(!dialog.open)dialog.showModal()
    detail(id)
  }}
}
// Keep dense timing displays in the Tab order once. Arrow keys navigate
// between recorded expectations, skipping gaps in the timeline.
function timingFocus(root,items,position,selected){
  const points=items.map(el=>({el,...position(el)}))
  const navigation=timingNavigation(points)
  const itemSet=new Set(items)
  let active=items.find(el=>el.dataset.expectation===selected)||items[0]
  for(const el of items)el.tabIndex=el===active?0:-1
  root.onfocusin=event=>{
    if(!itemSet.has(event.target)||event.target===active)return
    if(active)active.tabIndex=-1
    active=event.target;active.tabIndex=0
  }
  root.onkeydown=event=>{
    if(event.defaultPrevented||event.isComposing||event.keyCode===229||event.altKey||event.metaKey||event.shiftKey)return
    let pageRows=1
    if(event.key==='PageUp'||event.key==='PageDown'){
      const rows=navigation.rows
      if(rows.length>1){
        const a=rows[0].items[0].el.getBoundingClientRect().top
        const b=rows[1].items[0].el.getBoundingClientRect().top
        const spacing=Math.abs(b-a)||32
        const viewport=root.closest('.timing-wave-scroll,.timing-table-scroll')?.clientHeight||window.innerHeight
        pageRows=Math.max(1,Math.floor(viewport*0.85/spacing))
      }
    }
    const target=navigation.destination(event.target,event.key,{control:event.ctrlKey,pageRows})
    if(target){event.preventDefault();target.focus()}
  }
}
// The timeline is paged. Include registered relation endpoints outside the
// visible page using their version-fixed edge and domain, without fetching all steps.
export function occurrenceComparisonData(caseData){
  const steps=new Map((caseData.steps||[]).map(step=>[step.id,step]))
  const occurrences=new Map((caseData.occurrences||[]).map(o=>[o.id,o]))
  for(const [id,o] of Object.entries(caseData.relatedOccurrences||{})){
    if(!occurrences.has(id))occurrences.set(id,o)
    if(!steps.has(o.stepRef)&&Number.isSafeInteger(o.edge)&&o.domainRef)
      steps.set(o.stepRef,{id:o.stepRef,edge:o.edge,domainRef:o.domainRef})
  }
  return {steps,occurrences}
}
export function compareOccurrencePair(a,b,steps,relations,identities={},distinctPairs=[]){
  if(!a||!b||a.id===b.id)return null
  const sa=steps.get(a.stepRef),sb=steps.get(b.stepRef)
  const timing=!sa?.domainRef||!sb?.domainRef||!Number.isSafeInteger(sa.edge)||!Number.isSafeInteger(sb.edge)?'unknown':sa.domainRef!==sb.domainRef?'cross_domain_unexpanded':
    sa.edge===sb.edge?'same_edge':sa.edge<sb.edge?'before':'after'
  const ta=a.transactionLabel??a.transactionRef,tb=b.transactionLabel??b.transactionRef
  const transaction=ta==null||tb==null?'unknown':ta===tb?'same':'distinct'
  const parent=new Map()
  for(const [label,identity] of Object.entries(identities||{}))if(label!==identity)parent.set(label,identity)
  function root(label){
    let current=label
    while(parent.has(current)&&parent.get(current)!==current)current=parent.get(current)
    return current
  }
  for(const r of relations)if(r.kind==='same'){
    const x=root(r.leftLabel),y=root(r.rightLabel)
    if(x!==y)parent.set(y,x)
  }
  const distinct=[...(distinctPairs||[]).map(([a,b])=>[root(a),root(b)]),
    ...relations.filter(r=>r.kind==='distinct').map(r=>[root(r.leftLabel),root(r.rightLabel)])]
  const labels=o=>[...new Set([...(o.resourceLabels||[]),...(o.resourceLabel==null?[]:[o.resourceLabel])])]
  const left=labels(a),right=labels(b),states=new Set()
  for(const x of left)for(const y of right){
    const rx=root(x),ry=root(y)
    states.add(rx===ry?'same':distinct.some(([p,q])=>(p===rx&&q===ry)||(p===ry&&q===rx))?'distinct':'unknown')
  }
  const resource=!left.length||!right.length?'unbound':states.size===1?[...states][0]:'unknown'
  const phases=['pre','sample','post'],pa=phases.indexOf(a.samplingPhase),pb=phases.indexOf(b.samplingPhase)
  const sampleOrder=timing==='before'||timing==='after'?timing:
    timing!=='same_edge'||pa<0||pb<0?'unknown':pa===pb?'same':pa<pb?'before':'after'
  return {timing,transaction,resource,sampleOrder}
}

// A pair's start-edge ordering alone cannot distinguish overlap from
// interruption. Show only explicitly registered relations and their endpoints.
export function registeredTemporalRelations(a,b,relations,occurrences){
  if(!a||!b||a===b)return []
  return (relations||[]).filter(r=>(r.from===a&&r.to===b)||(r.from===b&&r.to===a)).map(r=>{
    const intervals=[]
    for(const [begin,end] of [[r.from,r.fromEnd],[r.to,r.toEnd]]){
      const x=occurrences?.[begin]?.edge,y=occurrences?.[end]?.edge
      if(Number.isSafeInteger(x)&&Number.isSafeInteger(y)&&y>=x)intervals.push([x,y])
    }
    const offset=Number.isSafeInteger(r.minOffset)&&Number.isSafeInteger(r.maxOffset)?
      [r.minOffset,r.maxOffset]:null
    return {kind:r.kind,from:r.from,to:r.to,domain:r.domainRef,intervals,offset}
  })
}

// Compare only the recorded endpoints on their declared clock. Geometry cannot
// prove a semantic interruption or establish that a waveform was executed.
export function evaluateTemporalGeometry(relation,occurrences){
  const unknown=reason=>({status:'unknown',reason,intervals:[]})
  const points=[relation.from,relation.to].map(id=>occurrences?.[id])
  const interval=['during','overlap','interrupted_by'].includes(relation.kind)
  if(interval)points.push(occurrences?.[relation.fromEnd],occurrences?.[relation.toEnd])
  if(points.some(p=>!p||!Number.isSafeInteger(p.edge)||p.edge<0||!p.domainRef))return unknown('端点または時刻未確認')
  if(!relation.domainRef||points.some(p=>p.domainRef!==relation.domainRef))return unknown('共通 domain 未確認')
  const [a,b,ae,be]=points
  if(interval){
    const transaction=p=>p.transactionLabel??p.transactionRef
    for(const [start,end] of [[a,ae],[b,be]]){
      if(!start.operationId||!end.operationId||transaction(start)==null||transaction(end)==null)
        return unknown('動作または transaction の対応未確認')
      if(start.operationId!==end.operationId||transaction(start)!==transaction(end)||end.edge<start.edge)
        return unknown('区間端点の対応が不正')
    }
    const intervals=[[a.edge,ae.edge],[b.edge,be.edge]]
    const satisfied=relation.kind==='overlap'?Math.max(a.edge,b.edge)<=Math.min(ae.edge,be.edge):
      a.edge<=b.edge&&b.edge<=ae.edge
    const reason=relation.kind==='overlap'?'区間の共通 edge を確認':relation.kind==='interrupted_by'?
      '中断候補の位置を確認。中断の意味は未確認':'第2動作の開始が第1区間内か確認'
    return {status:satisfied?'satisfied':'violated',reason,intervals}
  }
  if(!['same_edge','before'].includes(relation.kind))return unknown('未対応の関係')
  const lo=relation.minOffset,hi=relation.maxOffset
  if(!Number.isSafeInteger(lo)||!Number.isSafeInteger(hi)||lo>hi||lo<0)return unknown('offset 未確認')
  const delta=b.edge-a.edge
  const satisfied=relation.kind==='same_edge'?delta===0&&lo===0&&hi===0:lo>=1&&lo<=delta&&delta<=hi
  return {status:satisfied?'satisfied':'violated',reason:'edge 差 '+delta,intervals:[]}
}

