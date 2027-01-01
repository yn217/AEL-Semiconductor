import {openDecisionRecordEditor} from './decision-record-editor.mjs'
import {createDecisionEditor} from './decision-editor.mjs'
import {setupCombinationNavigation,takeCombinationResume} from '../../state/combination-navigation.mjs'

const stateLabels={defined:'記述あり',undefined:'未定義',unknown:'未判定',conflict:'競合',needs_review:'要レビュー'}
const gapLabels={spec_missing:'仕様欠落',evidence_unconfirmed:'根拠未確認',conflict:'競合'}
const verificationLabels={unassigned:'検証未割当',unlinked:'未リンク',not_run:'未実施',evidence_recorded:'実行証跡あり'}
export function gapLabel(cell){
  if(cell.specificationState==='unknown'&&Array.isArray(cell.matchedRuleIds)&&!cell.matchedRuleIds.length)
    return '規則なし・欠落候補'
  return cell.gapKind?gapLabels[cell.gapKind]||cell.gapKind:null
}
export function priorityWarning(rules){
  if(rules.some(rule=>rule.priority!=null&&!rule.priorityAnchorRefs?.length))
    return '優先順位の根拠が不足しています。順位だけでは競合を解消できません。'
  if(rules.some(rule=>rule.priority==null))
    return '優先順位が未指定の規則があります。競合の解消には根拠が必要です。'
  return '同順位や根拠の有効性を確認してください。'
}
export function rulePriorityLabel(rule){
  return rule.priority===null||rule.priority===undefined?'優先順位なし':
    '優先順位 '+rule.priority+(rule.priorityAnchorRefs?.length?'':' · 根拠未確認')
}
export function rowStateText(row,states=[...new Set(row.cells.map(cell=>cell.specificationState))]){
  const parts=[]
  if(row.applicability==='excluded')parts.push('承認済み対象外')
  if(row.reachability==='unreachable')parts.push('到達不能')
  if(row.stimulusLegality==='forbidden')parts.push('禁止')
  parts.push(states.map(s=>stateLabels[s]||s).join(' / '))
  return parts.join(' · ')
}
const CSV_ROW_LIMIT=200n
const CSV_FALLBACK_BYTES=32*1024*1024
import {createEvaluationRun,describeEvaluation} from './decision-coverage.mjs'
const CSV_PAGE_SIZE=100n
const CSV_GAP_PAGES=10

// Generated case IDs retain their full identity in selection and exports.
export function displayCaseId(id){
  const match=/^([A-Z][A-Z0-9_-]*-)([A-F0-9]{24,})$/.exec(id)
  return match?match[1]+match[2].slice(0,8)+'…'+match[2].slice(-4):id
}

// Keep the table reachable in one Tab stop even for large pages. Arrow keys
// move within the table, and pointer focus updates the next Tab entry point.
function rovingFocus(container,selector){
  const items=[...container.querySelectorAll(selector)]
  let active=items[0]
  for(const item of items)item.tabIndex=item===active?0:-1
  container.onfocusin=event=>{
    const item=event.target.closest(selector)
    if(!item||!container.contains(item)||item===active)return
    if(active)active.tabIndex=-1
    active=item;active.tabIndex=0
  }
}

// Gap pages can be empty while their cursor still advances. The server bounds
// each gap scan to 1,000 source rows; stop after ten pages or 200 results.
export function abortedExport(scanned,total,count){
  const error=Error(interruptionMessage(scanned,total,count))
  error.name='AbortError';error.progress={scanned,total,count}
  return error
}
export function interruptionMessage(scanned,total,count){
  const done=BigInt(scanned),all=total===null?null:BigInt(total)
  if(all===null)return 'CSV 出力を中断しました。未評価: 全範囲（総数未取得）。'
  if(done<0n||done>all)throw RangeError('Invalid progress range')
  if(done===all)return 'CSV 出力を中断しました（走査済み '+done+' / '+all+' 行、出力 '+count+' 行）。未評価: 0 行。出力は破棄しました。'
  return 'CSV 出力を中断しました（走査済み 0–'+done+' / '+all+' 行、出力 '+count+' 行）。未評価: '+
    (done+1n)+'–'+all+' 行（'+(all-done)+' 行）。出力は破棄しました。'
}
export async function collectDecisionExport(fetchPage,gapsOnly,signal){
  const rows=[]
  let cursor=0n,total=0n,axes=[],outputs=[],complete=false,pages=0
  while(rows.length<Number(CSV_ROW_LIMIT)&&pages<(gapsOnly?CSV_GAP_PAGES:2)){
    if(signal.aborted)throw abortedExport(cursor,pages?total:null,BigInt(rows.length))
    const size=CSV_ROW_LIMIT-BigInt(rows.length)<CSV_PAGE_SIZE?
      CSV_ROW_LIMIT-BigInt(rows.length):CSV_PAGE_SIZE
    const data=await fetchPage(cursor,size,gapsOnly)
    if(signal.aborted)throw abortedExport(cursor,pages?total:null,BigInt(rows.length))
    axes=data.axes;outputs=data.outputs
    const count=BigInt(data.total)
    if((pages&&count!==total)||count<cursor||data.rows.length>Number(size))
      throw Error('CSV 出力のページ位置が無効です。')
    total=count
    rows.push(...data.rows);pages++
    if(data.next===null){cursor=total;complete=true;break}
    const next=BigInt(data.next)
    if(next<=cursor||next>total)
      throw Error('CSV 出力のページ位置が無効です。')
    cursor=next
  }
  return {rows,axes,outputs,total,scanned:cursor,complete}
}

// Write one bounded page at a time. Gap pages may contain no rows while
// advancing the cursor; they must still be followed to the end.
export async function streamDecisionExport(fetchPage,write,gapsOnly,signal,onProgress=()=>{}){
  let cursor=0n,total=null,count=0n,first=true,layout=null
  while(true){
    if(signal.aborted)throw abortedExport(cursor,total,count)
    let data
    try{data=await fetchPage(cursor,CSV_PAGE_SIZE,gapsOnly)}
    catch(error){if(signal.aborted)throw abortedExport(cursor,total,count);throw error}
    if(signal.aborted)throw abortedExport(cursor,total,count)
    const currentTotal=BigInt(data.total)
    if((total!==null&&total!==currentTotal)||currentTotal<cursor||data.rows.length>Number(CSV_PAGE_SIZE))
      throw Error('CSV 出力のページ位置が無効です。')
    total=currentTotal
    const next=data.next===null?total:BigInt(data.next)
    if(next<cursor||next>total||(data.next!==null&&next===cursor))
      throw Error('CSV 出力のページ位置が無効です。')
    if(!Array.isArray(data.axes)||!Array.isArray(data.outputs)||!Array.isArray(data.rows)||
      (data.start!==undefined&&BigInt(data.start)!==cursor)||BigInt(data.rows.length)>next-cursor)
      throw Error('CSV 出力のページ内容が無効です。')
    const currentLayout=JSON.stringify([data.axes,data.outputs])
    if(layout!==null&&layout!==currentLayout)
      throw Error('CSV 出力中に列構成が変わりました。出力をやり直してください。')
    layout=currentLayout
    await write(buildDecisionCsv(data.axes,data.outputs,data.rows,{header:first}))
    first=false
    count+=BigInt(data.rows.length)
    cursor=next
    onProgress({scanned:cursor,total,count})
    if(data.next===null)return {scanned:cursor,total,count}
  }
}
export async function writeDecisionExport(writable,fetchPage,gapsOnly,signal,onProgress){
  try{
    const result=await streamDecisionExport(fetchPage,chunk=>writable.write(chunk),gapsOnly,signal,onProgress)
    if(signal.aborted)throw abortedExport(result.scanned,result.total,result.count)
    await writable.close()
    return result
  }catch(error){
    try{await writable.abort()}catch{}
    throw error
  }
}
// Evidence jumps are allowed only inside the snapshot and profile that produced the page.
export function evidenceJumpBlock(data,snapshot){
  if(!data)return '表示中の決定表を確認できないため、根拠へ移動できません。'
  if(!data.projectId||data.projectId!==snapshot.projectId)
    return '決定表のプロジェクトが表示中のプロジェクトと一致しません。再読込してください。'
  if(data.snapshotId!==snapshot.snapshotId)
    return '決定表の版（'+data.snapshotId+'）が表示中の版（'+snapshot.snapshotId+'）と異なります。再読込してください。'
  if(data.profileId!==snapshot.profileId)
    return '決定表の profile（'+data.profileId+'）が表示中の profile（'+snapshot.profileId+'）と異なるため、根拠を開けません。'
  return ''
}
// Row and cell links must carry the same version context into the source viewer.
export function decisionEvidenceTarget(data,snapshot,target,row=null){
  if(evidenceJumpBlock(data,snapshot)||!target?.artifact||!target?.span)return null
  const result={...target,sourceContext:{snapshotId:data.snapshotId,profileId:data.profileId,projectId:data.projectId}}
  const condition=decisionConditionSelection(data,snapshot,row)
  if(condition)result.conditionSelection=condition
  return result
}
export function decisionConditionSelection(data,snapshot,row){
  if(evidenceJumpBlock(data,snapshot))return null
  const entries=Object.entries(row?.selections||{})
  if(row?.id&&data.tableId&&data.previewDigest&&entries.length&&entries.length<=256&&
      entries.every(([axis,value])=>typeof value==='string'&&data.partitions?.[axis]?.includes(value))){
    return {projectId:data.projectId,snapshotId:data.snapshotId,profileId:data.profileId,
      instanceId:snapshot.instanceId??null,tableId:data.tableId,caseId:row.id,previewDigest:data.previewDigest,
      assignments:Object.fromEntries(entries)}
  }
  return null
}
// Restore by stable IDs and the exact evaluated revision. Column positions can
// change when the table is rebuilt, and old DOM buttons retain old evidence.
export function decisionSelectionContext(data){
  return data&&[data.projectId,data.snapshotId,data.profileId,data.tableId,data.previewDigest,data.reviewDigest].every(Boolean)
    ?[data.projectId,data.snapshotId,data.profileId,data.tableId,data.previewDigest,data.reviewDigest].join('\0'):null
}
// A newer selection or a closed dialog invalidates any pending draft lookup.
export function createDecisionRequestGate(){
  let current=null
  return {
    begin(){current?.abort();current=new AbortController();return current.signal},
    cancel(){current?.abort();current=null},
    isCurrent(signal){return !!current&&current.signal===signal&&!signal.aborted}
  }
}
export function evidenceLinkState(id,anchor,blocked){
  return {text:id+(anchor?' · 原文へ':' · 根拠未解決'),disabled:!anchor||!!blocked}
}
export function relatedReviewLabel(reviewState){
  return {approved:'承認済み',proposed:'候補',reproposed:'再候補',deferred:'保留',
    stale:'失効',rejected:'却下',invalid:'無効'}[reviewState]||reviewState||'状態未確認'
}
export function relatedLinkLabel(item){
  const via=item.patternId?' · パタン '+item.patternId+' ('+relatedReviewLabel(item.patternReviewState)+')':''
  return item.requirementId+' · '+item.artifactKind+' · '+item.anchorId+' · '+relatedReviewLabel(item.reviewState)+via
}
export function valueLabel(value){
  if(value.kind==='literal')return value.value.type+': '+value.value.value
  if(value.kind==='expression')return '式 [expression]: '+value.text
  const labels={hold:'保持',dont_care:'不問',undefined:'仕様未定義',unknown:'未判定',
    not_applicable:'対象外'}
  return (labels[value.kind]||value.kind)+' ['+value.kind+']'+(value.reason?' · '+value.reason:'')
}
// Keep exported values stable and machine-readable when UI labels are localized.
function exportValue(value){
  if(value.kind==='literal')return value.value.type+': '+value.value.value
  if(value.kind==='expression')return value.text
  return value.kind+(value.reason?' · '+value.reason:'')
}
export function ruleOutputEvidence(rule,outputId){
  const expectation=rule.expectations?.[outputId]
  if(!expectation)return null
  return {expectation,sourceAnchorRefs:[...(expectation.sourceAnchorRefs||[])],
    priorityAnchorRefs:[...(rule.priorityAnchorRefs||[])]}
}
export function rowHasGap(row){
  return row.applicability!=='excluded'&&row.cells.some(cell=>cell.specificationState!=='defined')
}
export function formatDecisionCsvCell(value){
  let text=String(value??'')
  if(/^[\t\r\n]/.test(text)||/^[\s\u0000-\u001f]*[=+\-@]/.test(text))text="'"+text
  if(/[",\r\n]/.test(text))return '"'+text.replace(/"/g,'""')+'"'
  return text
}
export function buildTwoAxisMatrix(rows,rowAxis,colAxis,outputId){
  const rowValues=[...new Set(rows.map(row=>row.selections[rowAxis]??''))].sort()
  const colValues=[...new Set(rows.map(row=>row.selections[colAxis]??''))].sort()
  const cells=new Map()
  for(const row of rows){
    const r=row.selections[rowAxis]??'', c=row.selections[colAxis]??''
    const key=r+'\0'+c
    if(!cells.has(key))cells.set(key,{count:0,gapCount:0,states:{},items:[]})
    const bucket=cells.get(key)
    const cell=row.cells.find(item=>item.outputId===outputId)
    const state=row.applicability==='excluded'?'excluded':cell?.specificationState??'unknown'
    bucket.count++
    if(state!=='defined'&&state!=='excluded')bucket.gapCount++
    bucket.states[state]=(bucket.states[state]||0)+1
    bucket.items.push({row,cell})
  }
  return {rowValues,colValues,cells}
}

// Coordinates describe actionable cells only. Skip empty intersections while
// preserving the requested row or column direction.
export function decisionMatrixDestination(cells,current,key,control=false){
  const ordered=[...cells].sort((a,b)=>a.row-b.row||a.col-b.col)
  if(!ordered.length)return null
  if(key==='Home'||key==='End'){
    const scope=control?ordered:ordered.filter(c=>c.row===current.row)
    return (key==='Home'?scope[0]:scope.at(-1))||null
  }
  const direction={ArrowLeft:[0,-1],ArrowRight:[0,1],ArrowUp:[-1,0],ArrowDown:[1,0]}[key]
  if(!direction)return null
  const [dy,dx]=direction
  const candidates=ordered.filter(c=>dy?c.col===current.col&&(c.row-current.row)*dy>0:
    c.row===current.row&&(c.col-current.col)*dx>0)
  candidates.sort((a,b)=>Math.abs(a.row-current.row)+Math.abs(a.col-current.col)-
    Math.abs(b.row-current.row)-Math.abs(b.col-current.col))
  return candidates[0]||null
}

// Transposition changes presentation only. Keep the scanned range and evidence
// buckets intact so a partial scan can be inspected without starting it again.
export function transposeDecisionMatrix(matrix){
  const cells=new Map()
  for(const [key,bucket] of matrix.cells){
    const separator=key.indexOf('\0')
    if(separator<0)throw Error('マトリクスの軸キーが無効です。')
    cells.set(key.slice(separator+1)+'\0'+key.slice(0,separator),bucket)
  }
  return {...matrix,cells,rowValues:matrix.colValues,colValues:matrix.rowValues}
}

// Aggregate bounded server pages without retaining every row. Keep the first
// evidence reference per cell so it can still open its original source.
// stopSignal ends the scan early and keeps the pages already aggregated.
export async function collectDecisionMatrix(fetchPage,{rowAxis,colAxis,outputId,signal,start=0n,total:initialTotal=null,stopSignal,onProgress}){
  const cells=new Map(),rowValues=new Set(),colValues=new Set()
  let cursor=start,total=initialTotal===null?null:BigInt(initialTotal),complete=false,stopped=false
  for(let page=0;page<100&&cursor-start<10000n;page++){
    if(signal.aborted)throw Error('マトリクス集計を中止しました。')
    if(stopSignal?.aborted){stopped=true;break}
    const pending=fetchPage(cursor)
    pending.catch(()=>{})
    let stopListener
    let data
    try{
      data=await (stopSignal?Promise.race([pending,new Promise(resolve=>{
        stopListener=()=>resolve(null)
        if(stopSignal.aborted)stopListener();else stopSignal.addEventListener('abort',stopListener,{once:true})
      })]).finally(()=>stopSignal.removeEventListener('abort',stopListener)):pending)
    }catch(error){
      if(stopSignal?.aborted&&!signal.aborted){stopped=true;break}
      throw error
    }
    if(signal.aborted)throw Error('マトリクス集計を中止しました。')
    if(stopSignal?.aborted||data===null){stopped=true;break}
    const count=BigInt(data.total)
    if((total!==null&&count!==total)||count<cursor)throw Error('マトリクスのページ位置が無効です。')
    total=count
    for(const row of data.rows){
      const r=row.selections[rowAxis]??'',c=row.selections[colAxis]??''
      rowValues.add(r);colValues.add(c)
      const key=r+'\0'+c
      if(!cells.has(key))cells.set(key,{count:0,gapCount:0,states:{},first:null,anchors:null,relatedLinks:null,relatedPatterns:null})
      const bucket=cells.get(key),cell=row.cells.find(item=>item.outputId===outputId)
      const state=row.applicability==='excluded'?'excluded':cell?.specificationState??'unknown'
      const firstGap=state!=='defined'&&state!=='excluded'&&bucket.gapCount===0
      bucket.count++;bucket.gapCount+=state==='defined'||state==='excluded'?0:1
      bucket.states[state]=(bucket.states[state]||0)+1
      if(cell&&(!bucket.first||firstGap||(bucket.row?.applicability==='excluded'&&row.applicability!=='excluded'))){
        bucket.first=cell;bucket.row=row;bucket.anchors=data.anchors;bucket.relatedLinks=data.relatedLinks
        bucket.relatedPatterns=data.relatedPatterns
      }
    }
    if(data.next===null){cursor=total;complete=true;onProgress?.(cursor,total);break}
    const next=BigInt(data.next)
    if(next<=cursor||next>total)throw Error('マトリクスのページ位置が無効です。')
    cursor=next
    onProgress?.(cursor,total)
  }
  return {cells,rowValues:[...rowValues],colValues:[...colValues],start,scanned:cursor,total,complete,stopped}
}
export function decisionRowDisplay(row,axes){
  return {
    caseId:row.id,
    shortId:displayCaseId(row.id),
    rowState:rowStateText(row),
    axes:axes.map(axis=>row.selections[axis]),
    cells:row.cells.map(cell=>({outputId:cell.outputId,state:cell.specificationState,
      expectationKind:cell.expectationCandidates.length===1?cell.expectationCandidates[0].kind:null,
      valueType:cell.expectationCandidates.length===1&&cell.expectationCandidates[0].kind==='literal'
        ?cell.expectationCandidates[0].value.type:null,
      stateLabel:stateLabels[cell.specificationState]||cell.specificationState,
      gapKind:cell.gapKind??null,gapLabel:gapLabel(cell),
      expectation:cell.expectationCandidates.map(valueLabel).join(' / '),
      text:(cell.candidateConflict?'候補間の競合 · ':'')+(gapLabel(cell)||stateLabels[cell.specificationState]||cell.specificationState)+' · '+
        (cell.expectationCandidates.map(valueLabel).join(' / ')||'根拠なし')}))
  }
}
export function buildDecisionCsv(axes,outputs,rows,{header=true}={}){
  const evidenceFields=['rules','sourceAnchors','verification','obligations','traces','evidence']
  const columns=['caseId',...axes,'rowState',...outputs.flatMap(id=>[id+':state',id+':gap',id+':expectation']),'hasGap',
    ...outputs.flatMap(id=>evidenceFields.map(field=>id+':'+field))]
  const lines=header?[columns.map(formatDecisionCsvCell).join(',')]:[]
  for(const row of rows){
    const byOutput=new Map(row.cells.map(cell=>[cell.outputId,cell]))
    const values=[row.id,...axes.map(axis=>row.selections[axis]??''),rowStateText(row)]
    for(const output of outputs){
      const cell=byOutput.get(output)
      values.push(cell?.specificationState??'unknown')
      values.push(cell?gapLabel(cell)??'':'')
      values.push(cell?.expectationCandidates?.map(exportValue).join(' / ')||'')
    }
    values.push(rowHasGap(row)?'true':'false')
    for(const output of outputs){
      const cell=byOutput.get(output)
      const anchors=[...new Set((cell?.expectationCandidates||[]).flatMap(value=>value.sourceAnchorRefs||[]))].sort()
      values.push((cell?.matchedRuleIds||[]).join(' / '),anchors.join(' / '),cell?.verificationState||'')
      values.push((cell?.obligationRefs||[]).join(' / '),(cell?.traceRefs||[]).join(' / '),(cell?.evidenceRefs||[]).join(' / '))
    }
    lines.push(values.map(formatDecisionCsvCell).join(','))
  }
  return (header?'\ufeff':'')+(lines.length?lines.join('\r\n')+'\r\n':'')
}

function appendChangedCells(container, comparison){
  if(!comparison)return
  const details=document.createElement('details'), summary=document.createElement('summary')
  summary.textContent='同一条件の出力候補差分 · '+comparison.examples.length+' 件'+
    (comparison.complete?'':' · 上限により未評価あり')
  details.append(summary)
  for(const example of comparison.examples){
    const item=document.createElement('details'), title=document.createElement('summary')
    title.textContent=Object.entries(example.selections).map(([axis,value])=>axis+'='+value).join(' · ')
    item.append(title)
    for(const output of example.outputs){
      const line=document.createElement('p')
      const describe=(values,count)=>values.map(v=>v.ruleId+' · '+valueLabel(v.value)+
        (v.priority==null?'':' · 優先順位 '+v.priority)).join(' / ')+
        (count>values.length?' … ('+count+' 件)':'')||'候補なし'
      line.textContent=output.outputId+' · '+describe(output.before,output.beforeCount)+' → '+describe(output.after,output.afterCount)
      item.append(line)
    }
    if(example.outputCount>example.outputs.length){
      const omitted=document.createElement('p');omitted.textContent='出力 '+example.outputCount+' 件中の先頭 '+example.outputs.length+' 件';item.append(omitted)
    }
    details.append(item)
  }
  container.append(details)
}

export function approvalImpactLines(value){
  const lines=['変更された承認済み規則 '+value.changedRulesCount+' 件 · '+value.changedRules.join(', ')+
    (value.domainOrOutputsChanged?' · 条件領域または出力が変更されています。':'')]
  const count=Number(value.coverageChangedRulesCount||0)
  if(count>0){
    const ids=value.coverageChangedRules||[]
    lines.push('軸の変更で適用範囲が変わる承認済み規則 '+count+' 件 · '+ids.join(', ')+(count>ids.length?' …':'')+
      ' · 規則自体は未変更ですが、再レビューが必要です。')
  }
  for(const [prefix,label] of [['overlapping','変更規則と条件・出力が重なる承認済み規則'],
    ['outputChanged','出力定義が変わる承認済み規則']]){
    const total=Number(value[prefix+'RulesCount']||0), ids=value[prefix+'Rules']||[]
    if(total)lines.push(label+' '+total+' 件 · '+ids.join(', ')+(total>ids.length?' …':'')+' · 再レビューが必要です。')
  }
  if(value.overlapAnalysisComplete===false)lines.push('重複解析は上限に達したため、未確認の承認も再レビュー対象に含めています。')
  return lines
}

export function setupDecisionPreview(button,{request,snapshot,openPattern=()=>false}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','決定表の候補評価')
  dialog.innerHTML='<header><strong>決定表の候補評価</strong><button data-close>閉じる</button></header>'+
    '<p>未承認の仕様候補。実行結果や検証合格を表しません。</p><p role="status"></p>'+
    '<div data-table-picker hidden><label>登録済み決定表 <select data-table-select></select></label>'+
    '<button type="button" data-table-more hidden>次の一覧</button><span data-table-status role="status"></span></div>'+
    '<div class="decision-filters"><label>条件軸 <select data-axis></select></label>'+
    '<label>区分を検索 <input data-value list="decision-values"><datalist id="decision-values"></datalist></label>'+
    '<button data-add>絞り込む</button><button data-clear>条件を解除</button>'+
    '<label><input type="checkbox" data-gaps-only> 不足のみ表示（最大1000行ずつ走査）</label>'+
    '<button data-export-csv>CSV 出力</button><button data-cancel-csv hidden>CSV 中断</button><button data-edit>候補を編集</button><button data-diff>保存候補の差分</button>'+
    '<label><input type="checkbox" data-draft-view> 保存候補を表示</label><span data-filters></span></div>'+
    '<form class="decision-filters" data-search-form><label>ケース・軸・出力・規則を検索 '+
    '<input data-search maxlength="128" type="search"></label><button type="submit">検索</button>'+
    '<button type="button" data-search-clear>検索解除</button><span>最大1000行ずつ走査</span></form>'+
    '<div class="decision-filters"><label><input type="checkbox" data-matrix-toggle> 2軸マトリクス</label>'+
    '<label>行軸 <select data-matrix-row></select></label>'+
    '<label>列軸 <select data-matrix-col></select></label>'+
    '<button type="button" data-matrix-transpose disabled>行と列を入れ替え</button>'+
    '<label>出力 <select data-matrix-output></select></label></div>'+
    '<p>Ctrl で複数選択、Shift で範囲選択できます。列境界はドラッグまたは矢印キーで調整します。</p>'+
    '<div class="decision-scroll"><table role="grid"><colgroup></colgroup><thead></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><button data-next>次へ</button></nav>'+
    '<nav data-matrix-nav hidden><button data-matrix-prev>前の集計範囲</button><button data-matrix-next>次の集計範囲</button><button data-matrix-stop disabled>集計を中断</button></nav>'+
    '<nav data-axis-nav hidden><button data-row-prev>行軸 −</button><button data-row-next>行軸 ＋</button>'+
    '<button data-col-prev>列軸 −</button><button data-col-next>列軸 ＋</button></nav>'+
    '<section data-detail aria-label="セルの根拠"></section>'
  document.body.append(dialog)
  const conditionSync=setupCombinationNavigation(dialog,'decision',snapshot)
  const sharedCondition=document.createElement('button')
  sharedCondition.type='button';sharedCondition.textContent='共有条件で絞り込む';sharedCondition.disabled=true
  dialog.querySelector('[data-clear]').after(sharedCondition)
  function sharedAssignment(){
    const selection=conditionSync.read()
    if(!selection||!lastData||selection.tableId!==lastData.tableId||
      selection.previewDigest!==lastData.previewDigest)return null
    const entries=Object.entries(selection.assignments)
    return entries.length&&entries.every(([axis,value])=>lastData.partitions?.[axis]?.includes(value))?entries:null
  }
  function updateSharedButton(){sharedCondition.disabled=!sharedAssignment()}
  conditionSync.subscribe(updateSharedButton)
  sharedCondition.onclick=()=>{
    const entries=sharedAssignment()
    if(!entries)return
    filters.clear()
    for(const [axis,value] of entries)filters.set(axis,value)
    filterLabels();page(0n)
  }
  const diffDialog=document.createElement('dialog')
  diffDialog.className='decision-preview'
  diffDialog.setAttribute('aria-label','決定表候補の差分')
  diffDialog.innerHTML='<header><strong>決定表候補の差分</strong><button data-close>閉じる</button></header><section data-content role="status"></section>'
  document.body.append(diffDialog)
  let diffTicket=0
  diffDialog.addEventListener('close',()=>diffTicket++)
  diffDialog.querySelector('[data-close]').onclick=()=>diffDialog.close()
  dialog.querySelector('[data-diff]').onclick=async()=>{
    const ticket=++diffTicket, content=diffDialog.querySelector('[data-content]')
    content.textContent='読み込み中…';diffDialog.showModal()
    try{
      const query=new URLSearchParams({snapshot:snapshot.snapshotId})
      if(canonicalTable)query.set('table',canonicalTable)
      const endpoint=canonicalTable?'/api/v1/decision-record-draft?':'/api/v1/decision-draft?'
      const options={headers:{'X-SAEL-Session':snapshot.session||''}}
      const draft=await request(endpoint+query,options)
      if(!draft.ok)throw Error('候補を取得できません。')
      const context=await draft.json()
      if(!context.revision||context.stale)throw Error('現行版の保存候補がありません。')
      query.set('diff',String(context.revision))
      const response=await request(endpoint+query,options)
      if(!response.ok)throw Error('候補の版が変わりました。')
      const diff=await response.json()
      if(ticket!==diffTicket)return
      content.replaceChildren()
      const summary=document.createElement('p')
      summary.textContent='候補版 '+diff.revision+' · 追加座標 '+diff.newCoordinates.count+' · 削除座標 '+diff.removedCoordinates.count
      content.append(summary)
      if(diff.recordFields&&Object.keys(diff.recordFields).length){
        const heading=document.createElement('h3'),fields=document.createElement('pre')
        heading.textContent='レコード属性・ドメイン制約の変更'
        fields.textContent=JSON.stringify(diff.recordFields,null,2);content.append(heading,fields)
      }
      if(diff.titleChange){
        const title=document.createElement('p');title.textContent='表題: '+diff.titleChange.before+' → '+diff.titleChange.after;content.append(title)
      }
      if(diff.previousVersion){
        const previous=diff.previousVersion, details=document.createElement('details'), summary=document.createElement('summary')
        summary.textContent='前候補版 '+previous.fromRevision+' → '+previous.toRevision+' の差分'
        const counts=document.createElement('p')
        counts.textContent='追加座標 '+previous.newCoordinates.count+' · 削除座標 '+previous.removedCoordinates.count
        details.append(summary,counts)
        if(previous.recordFields&&Object.keys(previous.recordFields).length){
          const fields=document.createElement('pre')
          fields.textContent=JSON.stringify(previous.recordFields,null,2);details.append(fields)
        }
        appendChangedCells(details,previous.changedCells)
        for(const [kind,changes] of Object.entries(previous.changes)){
          const line=document.createElement('p')
          line.textContent={axes:'条件軸',outputs:'出力',rules:'規則'}[kind]+' · '+
            [['追加',changes.added],['削除',changes.removed],['変更',changes.changed]]
              .filter(([,group])=>group.count).map(([label,group])=>label+' '+group.count+' ('+group.ids.join(', ')+')').join(' · ')
          details.append(line)
          if(kind==='axes')for(const change of changes.details){
            const value=document.createElement('pre');value.textContent=JSON.stringify(change,null,2);details.append(value)
          }
        }
        content.append(details)
      }
      for(const [label,rows] of [['追加座標の例',diff.newCoordinates],['削除座標の例',diff.removedCoordinates]]){
        if(rows.count==='0')continue
        const heading=document.createElement('h3');heading.textContent=label+(rows.truncated?'（先頭20件）':'')
        const pre=document.createElement('pre');pre.textContent=JSON.stringify(rows.examples,null,2);content.append(heading,pre)
      }
      appendChangedCells(content,diff.changedCells)
      for(const [kind,changes] of Object.entries(diff.changes)){
        const groups=[['追加',changes.added],['削除',changes.removed],['変更',changes.changed]].filter(([,group])=>group.count)
        if(!groups.length)continue
        const heading=document.createElement('h3');heading.textContent={axes:'条件軸',outputs:'出力',rules:'規則'}[kind]
        content.append(heading)
        for(const [label,group] of groups){
          const details=document.createElement('details'), summary=document.createElement('summary')
          summary.textContent=label+' '+group.count+' 件'
          const ids=document.createElement('p');ids.textContent=group.ids.join(', ')+(group.count>group.ids.length?' …':'')
          details.append(summary,ids)
          if(label==='変更')for(const detail of changes.details){
            const item=document.createElement('details'), name=document.createElement('summary')
            name.textContent=detail.id;item.append(name)
            if(detail.omitted){const p=document.createElement('p');p.textContent='詳細はサイズ上限のため省略されました。';item.append(p)}
            else for(const [field,value] of Object.entries(detail.fields)){
              const p=document.createElement('p'), pre=document.createElement('pre')
              p.textContent=field;pre.textContent='変更前\n'+JSON.stringify(value.before,null,2)+'\n変更後\n'+JSON.stringify(value.after,null,2)
              item.append(p,pre)
            }
            details.append(item)
          }
          content.append(details)
        }
      }
      const note=document.createElement('p')
      note.textContent='基準版の承認 '+diff.baseApprovals.count+' 件 · '+diff.baseApprovals.ids.join(', ')+' · '+diff.approvalNote
      if(diff.tableApprovalImpact?.requiresReview){
        note.textContent+=' · 変更項目: '+diff.tableApprovalImpact.changedFields.join(', ')+'。基準版の承認は再レビュー対象です。'
      }
      content.append(note)
      if(diff.approvalImpact){
        for(const text of approvalImpactLines(diff.approvalImpact)){
          const impact=document.createElement('p');impact.textContent=text;content.append(impact)
        }
      }
    }catch(error){if(ticket===diffTicket)content.textContent=error.message}
  }
  const editor=document.createElement('dialog')
  editor.className='decision-preview'
  editor.setAttribute('aria-label','決定表のローカル候補編集')
  editor.innerHTML='<header><strong>決定表のローカル候補</strong><button data-close>閉じる</button></header>'+
    '<p>仕様原文と候補元ファイルは変更しません。保存しても承認されません。</p>'+
    '<section data-editor-form></section>'+
    '<label hidden>条件軸・出力・規則（JSON）<textarea data-table rows="20" spellcheck="false" style="width:100%;font-family:monospace"></textarea></label>'+
    '<label>変更理由 <input data-reason maxlength="2000"></label>'+
    '<button data-rebase hidden>現行版を基準に再確認</button><button data-save>候補を保存</button><button data-discard hidden>未保存の編集を破棄</button><p role="status"></p>'
  document.body.append(editor)
  let draftContext=null
  const draftStatus=editor.querySelector('[role=status]'), draftText=editor.querySelector('[data-table]')
  const candidateEditor=createDecisionEditor(editor.querySelector('[data-editor-form]'),draftText)
  const saveDraft=editor.querySelector('[data-save]')
  const rebaseDraft=editor.querySelector('[data-rebase]')
  let rebasing=false,dirty=false,savingDraft=false,draftLoad=null
  const discardDraft=editor.querySelector('[data-discard]')
  function markDraftDirty(){
    if(!draftContext)return
    dirty=true;discardDraft.hidden=false
  }
  editor.addEventListener('input',markDraftDirty)
  editor.querySelector('[data-editor-form]').addEventListener('click',event=>{
    if(event.target.closest('button'))markDraftDirty()
  })
  discardDraft.onclick=()=>{
    if(!window.confirm('未保存の編集を破棄しますか？'))return
    dirty=false;discardDraft.hidden=true;draftContext=null;rebasing=false
    editor.close()
  }
  editor.addEventListener('cancel',event=>{if(savingDraft)event.preventDefault()})
  editor.addEventListener('close',()=>{
    draftLoad?.abort();draftLoad=null
    if(!dirty)draftContext=null
  })
  window.addEventListener('beforeunload',event=>{
    if(dirty){event.preventDefault();event.returnValue=''}
  })
  window.addEventListener('sael:permission-revoked',()=>{
    draftLoad?.abort();dirty=false;draftContext=null
    candidateEditor.clear();editor.querySelector('[data-reason]').value=''
    if(editor.open)editor.close()
  })
  const draftView=dialog.querySelector('[data-draft-view]')
  const tablePicker=dialog.querySelector('[data-table-picker]'), tableSelect=dialog.querySelector('[data-table-select]')
  const tableMore=dialog.querySelector('[data-table-more]'), tableStatus=dialog.querySelector('[data-table-status]')
  let canonicalTable=null,tableCursor=null,tableLoad=0,tablesStarted=false
  function bindTable(query){if(canonicalTable)query.set('table',canonicalTable);return query}
  function requestDecisionPage(query,options){
    if(query.has('table')&&query.has('draft')){
      const recordQuery=new URLSearchParams(query)
      recordQuery.set('revision',recordQuery.get('draft'));recordQuery.delete('draft')
      return request('/api/v1/decision-record-draft?'+recordQuery,options)
    }
    return request('/api/v1/decision-preview?'+query,options)
  }
  const recordSource=kind=>kind==='canonical'||kind==='record-draft'
  async function loadTables(cursor=null){
    const ticket=++tableLoad
    tableMore.disabled=true;tableStatus.textContent='一覧を取得中…'
    try{
      const query=new URLSearchParams({snapshot:snapshot.snapshotId,profile:snapshot.profileId,limit:'100'})
      if(cursor)query.set('cursor',cursor)
      const response=await request('/api/v1/decision-tables?'+query,{headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('決定表一覧を取得できません。')
      const data=await response.json()
      if(ticket!==tableLoad||!dialog.open)return
      if(data.snapshotId!==snapshot.snapshotId||data.profileId!==snapshot.profileId)throw Error('一覧の版が変わりました。')
      if(!cursor)tableSelect.replaceChildren()
      for(const table of data.data)if(![...tableSelect.options].some(o=>o.value===table.id))
        tableSelect.add(new Option(table.title+' · '+table.id,table.id))
      if(![...tableSelect.options].some(o=>o.value===canonicalTable))
        tableSelect.add(new Option(canonicalTable,canonicalTable))
      tableSelect.value=canonicalTable
      tableCursor=data.nextCursor;tableMore.hidden=!tableCursor;tableStatus.textContent=''
    }catch(error){if(ticket===tableLoad)tableStatus.textContent=error.message}
    finally{if(ticket===tableLoad)tableMore.disabled=false}
  }
  tableMore.onclick=()=>{if(tableCursor)loadTables(tableCursor)}
  tableSelect.onchange=()=>{
    draftLookup.cancel();draftView.checked=false;draftRevision=null
    canonicalTable=tableSelect.value;digest=null;reviewDigest=null;retainedCell=null
    filters.clear();gapsOnly.checked=false;search='';searchInput.value='';history.length=0;filterLabels();page(0n)
  }
  let draftRevision=null
  const draftLookup=createDecisionRequestGate()
  dialog.querySelector('[data-edit]').onclick=async()=>{
    if(recordSource(lastData?.sourceKind)&&canonicalTable){
      openDecisionRecordEditor({tableId:canonicalTable,snapshot,request,
        onSaved:saved=>{
          draftLookup.cancel();draftRevision=saved.revision;draftView.checked=true
          digest=null;reviewDigest=null;history.length=0;filters.clear();filterLabels();page(0n)
        }})
      return
    }
    if(dirty&&draftContext){editor.showModal();return}
    draftLoad?.abort()
    const controller=draftLoad=new AbortController()
    draftContext=null;rebasing=false;rebaseDraft.hidden=true;saveDraft.disabled=true;draftText.value=''
    editor.querySelector('[data-reason]').value=''
    draftStatus.textContent='候補を読み込み中…';editor.showModal()
    try{
      const response=await request('/api/v1/decision-draft?'+new URLSearchParams({snapshot:snapshot.snapshotId}),{
        signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('候補を取得できません。')
      const loaded=await response.json()
      if(controller.signal.aborted||!editor.open)return
      draftContext=loaded
      candidateEditor.load(draftContext.table)
      draftStatus.textContent=draftContext.stale?'元の版が変わっています。候補を再確認してください。':
        '候補版 '+draftContext.revision
      saveDraft.disabled=!!draftContext.stale
      rebaseDraft.hidden=!draftContext.stale
    }catch(error){if(!controller.signal.aborted)draftStatus.textContent=error.message}
  }
  editor.querySelector('[data-close]').onclick=()=>editor.close()
  rebaseDraft.onclick=()=>{
    if(!draftContext?.stale)return
    draftContext.baseDigest=draftContext.currentBaseDigest
    markDraftDirty()
    rebasing=true;rebaseDraft.hidden=true;saveDraft.disabled=false
    draftStatus.textContent='現行の原文と候補を照合し、変更理由を入力して保存してください。'
  }
  saveDraft.onclick=async()=>{
    if(!draftContext)return
    if(savingDraft)return
    savingDraft=true;saveDraft.disabled=true
    editor.querySelector('[data-close]').disabled=true;discardDraft.disabled=true
    try{
      const table=candidateEditor.read(),reason=editor.querySelector('[data-reason]').value
      if(!reason.trim())throw Error('変更理由を入力してください。')
      const response=await request('/api/v1/decision-draft',{method:'POST',headers:{
        'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshotId:snapshot.snapshotId,baseDigest:draftContext.baseDigest,
          revision:draftContext.revision,table,reason,rebase:rebasing})})
      if(!response.ok)throw Error(response.status===409?'版が変わりました。閉じて開き直してください。':'候補を保存できません。JSONと参照を確認してください。')
      const saved=await response.json()
      if(!draftContext)return
      draftContext=saved
      dirty=false;discardDraft.hidden=true
      rebasing=false
      draftStatus.textContent='候補版 '+draftContext.revision+' を保存しました。未承認です。'
      draftLookup.cancel();draftRevision=draftContext.revision
      draftView.checked=true
      digest=null;reviewDigest=null;history.length=0;filters.clear()
      editor.close();page(0n)
    }catch(error){draftStatus.textContent=error.message}
    finally{
      savingDraft=false;saveDraft.disabled=false
      editor.querySelector('[data-close]').disabled=false;discardDraft.disabled=false
    }
  }
  const status=dialog.querySelector('[role=status]'), head=dialog.querySelector('thead')
  const body=dialog.querySelector('tbody'), detail=dialog.querySelector('[data-detail]')
  detail.id='decision-cell-detail'
  let detailOrigin=null
  dialog.addEventListener('keydown',event=>{
    if(event.key!=='Escape'||!detail.childNodes.length)return
    event.preventDefault();event.stopPropagation()
    const current=body.querySelector('[aria-selected="true"]')
    for(const cell of body.querySelectorAll('[aria-selected="true"]'))cell.setAttribute('aria-selected','false')
    selected.clear();pivot=null;retainedCell=null;matrixSelection=null;detail.replaceChildren()
    if(detailOrigin?.isConnected){
      if(detailOrigin.hasAttribute('aria-expanded'))detailOrigin.setAttribute('aria-expanded','false')
      detailOrigin.focus()
    }else (current||matrixToggle)?.focus()
    detailOrigin=null
  })
  const prev=dialog.querySelector('[data-prev]'), next=dialog.querySelector('[data-next]')
  const gapsOnly=dialog.querySelector('[data-gaps-only]'), exportCsv=dialog.querySelector('[data-export-csv]'), cancelCsv=dialog.querySelector('[data-cancel-csv]')
  const searchInput=dialog.querySelector('[data-search]')
  let search=''
  dialog.querySelector('[data-search-form]').onsubmit=event=>{
    event.preventDefault();search=searchInput.value.trim();page(0n)
  }
  dialog.querySelector('[data-search-clear]').onclick=()=>{searchInput.value='';search='';page(0n)}
  const matrixToggle=dialog.querySelector('[data-matrix-toggle]')
  const matrixRow=dialog.querySelector('[data-matrix-row]')
  const matrixCol=dialog.querySelector('[data-matrix-col]')
  const transpose=dialog.querySelector('[data-matrix-transpose]')
  const matrixOutput=dialog.querySelector('[data-matrix-output]')
  let controller=null, exportController=null, cancelled=null, matrixController=null, matrixData=null, matrixStop=null
  const matrixRun=createEvaluationRun()
  let offset=0n, following=null, digest=null, reviewDigest=null, lastData=null
  const scanRun=createEvaluationRun(), scanPanel=document.createElement('section')
  scanPanel.setAttribute('aria-label','決定表の範囲評価')
  scanPanel.innerHTML='<button type="button" data-scan-start>全範囲を評価</button> '+
    '<button type="button" data-scan-stop disabled>評価を中断</button> '+
    '<span data-scan-status role="status"></span><details hidden><summary>評価済みページ</summary>'+
    '<nav><button type="button" data-scan-prev>前の評価ページ</button> '+
    '<button type="button" data-scan-next>次の評価ページ</button></nav><pre data-scan-rows></pre></details>'
  dialog.querySelector('[data-search-form]').after(scanPanel)
  const scanStart=scanPanel.querySelector('[data-scan-start]'), scanStop=scanPanel.querySelector('[data-scan-stop]')
  const scanStatus=scanPanel.querySelector('[data-scan-status]'), scanDetails=scanPanel.querySelector('details')
  const scanPrev=scanPanel.querySelector('[data-scan-prev]'), scanNext=scanPanel.querySelector('[data-scan-next]')
  let scanController=null, scanId=null, scanCursor=0n, scanPages=[], scanIndex=-1, scanLast=null
  function resetScan(){
    scanController?.abort();scanController=null;scanId=null;scanCursor=0n;scanPages=[];scanIndex=-1;scanLast=null;scanContext=null
    scanStart.textContent='全範囲を評価';scanStart.disabled=!lastData;scanStop.disabled=true
    scanStatus.textContent='';scanDetails.hidden=true;scanDetails.open=false
  }
  function showScanPage(data,index){
    scanIndex=index;scanDetails.hidden=false
    scanPanel.querySelector('[data-scan-rows]').textContent=data.rows.map(row=>
      row.id+' · '+Object.entries(row.selections).map(([k,v])=>k+'='+v).join(' · ')+'\n'+
      row.cells.map(cell=>cell.outputId+': '+(cell.expectationCandidates.map(valueLabel).join(' / ')||'根拠なし')+
        ' · '+(stateLabels[cell.specificationState]||cell.specificationState)).join('\n')).join('\n\n')
    scanPrev.disabled=index<=0||!scanStop.disabled;scanNext.disabled=index>=scanPages.length-1||!scanStop.disabled
  }
  async function scanFetch(cursor,signal,context){
    const query=new URLSearchParams({snapshot:snapshot.snapshotId,start:String(cursor),size:'100'})
    if(context.tableId)query.set('table',context.tableId)
    if(context.draft)query.set('draft',String(context.draft))
    if(context.filters.size)query.set('filter',JSON.stringify(Object.fromEntries(context.filters)))
    if(context.gaps)query.set('gaps','1')
    if(context.search)query.set('q',context.search)
    const response=await requestDecisionPage(query,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
    if(!response.ok)throw Error('評価ページを取得できません。')
    const data=await response.json()
    if(evidenceJumpBlock(data,snapshot)||data.previewDigest!==context.digest||data.reviewDigest!==context.review||
      BigInt(data.total)!==context.total)throw Error('評価対象の版が変わりました。再表示してください。')
    return data
  }
  let scanContext=null
  scanStart.onclick=async()=>{
    if(!lastData||scanController)return
    if(!scanContext||scanCursor>=scanContext.total){
      resetScan()
      scanContext={tableId:canonicalTable,draft:draftView.checked?draftRevision:null,filters:new Map(filters),
        gaps:gapsOnly.checked,search,digest:lastData.previewDigest,review:lastData.reviewDigest,total:BigInt(lastData.total)}
    }
    if(scanPages.length>=10000){scanPages=[];scanIndex=-1;scanLast=null}
    const context=scanContext, active=scanController=new AbortController()
    const id=scanId=scanRun.begin(context.total)
    if(scanCursor>0n)scanRun.record(id,scanCursor)
    scanStart.disabled=true;scanStop.disabled=false;scanPrev.disabled=scanNext.disabled=true
    scanStatus.textContent=describeEvaluation(scanRun.snapshot())
    let failed=false
    try{
      while(scanCursor<context.total){
        const data=await scanFetch(scanCursor,active.signal,context)
        if(active.signal.aborted||scanId!==id)return
        const next=data.next===null?context.total:BigInt(data.next)
        if(next<=scanCursor||next>context.total)throw Error('評価ページの位置が無効です。')
        scanPages.push(scanCursor);scanCursor=next;scanLast=data
        scanRun.record(id,scanCursor);showScanPage(data,scanPages.length-1)
        scanStatus.textContent=describeEvaluation(scanRun.snapshot())
        if(scanPages.length>=10000&&scanCursor<context.total){scanRun.finish(id);break}
      }
    }catch(error){if(!active.signal.aborted&&scanId===id){failed=true;scanRun.finish(id);scanStatus.textContent=error.message+' · '+describeEvaluation(scanRun.snapshot())}}
    finally{
      if(scanController===active){scanController=null;scanStop.disabled=true;scanStart.disabled=false
        scanStart.textContent=scanCursor<context.total?'評価を再開':'全範囲を再評価'
        if(scanLast)showScanPage(scanLast,scanPages.length-1)
        if(!failed&&scanRun.snapshot()?.status==='capped'&&!active.signal.aborted)scanStatus.textContent=describeEvaluation(scanRun.snapshot())}
    }
  }
  scanStop.onclick=()=>{
    if(!scanRun.stop(scanId))return
    scanController?.abort();scanController=null;scanStop.disabled=true;scanStart.disabled=false
    scanStart.textContent='評価を再開';scanStatus.textContent=describeEvaluation(scanRun.snapshot())
    if(scanLast)showScanPage(scanLast,scanPages.length-1)
  }
  async function browseScan(index){
    if(scanController||!scanContext||index<0||index>=scanPages.length)return
    const active=scanController=new AbortController()
    try{
      const data=await scanFetch(scanPages[index],active.signal,scanContext)
      if(!active.signal.aborted&&scanController===active)showScanPage(data,index)
    }catch(error){if(!active.signal.aborted)scanStatus.textContent=error.message}
    finally{if(scanController===active)scanController=null}
  }
  scanPrev.onclick=()=>browseScan(scanIndex-1);scanNext.onclick=()=>browseScan(scanIndex+1)
  const ruleDialog=document.createElement('dialog')
  ruleDialog.className='decision-preview'
  ruleDialog.setAttribute('aria-label','決定規則の候補レビュー')
  ruleDialog.innerHTML='<header><strong>決定規則の候補レビュー</strong><button data-close>閉じる</button></header>'+
    '<p>原文と期待を確認してください。ローカル候補の評価にのみ反映します。</p>'+
    '<section data-rule></section><section data-anchors></section>'+
    '<label>確認者 <input data-reviewer maxlength="100"></label>'+
    '<label>理由 <textarea data-reason maxlength="2000"></textarea></label>'+
    '<button data-approve>候補を承認</button><button data-reject>候補を却下</button><p data-message role="status"></p>'
  document.body.append(ruleDialog)
  const compareDialog=document.createElement('dialog')
  compareDialog.className='decision-preview rule-comparison'
  compareDialog.setAttribute('aria-label','適用規則の比較')
  compareDialog.innerHTML='<header><strong>適用規則の比較</strong><button data-close>閉じる</button></header>'+
    '<p data-status role="status"></p><div data-cards></div>'
  document.body.append(compareDialog)
  let compareTicket=0
  let evidenceRow=null
  compareDialog.addEventListener('close',()=>compareTicket++)
  compareDialog.querySelector('[data-close]').onclick=()=>compareDialog.close()
  function jumpFromRule(anchor){
    const detail=decisionEvidenceTarget(lastData,snapshot,anchor&&{
      artifact:anchor.artifact,hash:anchor.hash,span:anchor.span,search:true},evidenceRow)
    if(!detail)return
    compareDialog.close();ruleDialog.close();leaveForSource()
    window.dispatchEvent(new CustomEvent('sael:source-jump',{detail}))
  }
  async function compareRules(ids,outputId=null,conflict=false){
    const ticket=++compareTicket, cards=compareDialog.querySelector('[data-cards]')
    const status=compareDialog.querySelector('[data-status]')
    cards.replaceChildren();status.textContent='読み込み中…';compareDialog.showModal()
    const list=ids.slice(0,8), rules=[]
    for(const id of list){
      try{
        const query=new URLSearchParams({snapshot:snapshot.snapshotId,rule:id})
        if(draftView.checked&&draftRevision)query.set('draft',String(draftRevision))
        const response=await request('/api/v1/decision-rule-review?'+query,{headers:{'X-SAEL-Session':snapshot.session||''}})
        if(!response.ok)throw Error('規則を取得できません。')
        const ctx=await response.json()
        if(ticket!==compareTicket||!compareDialog.open)return
        if(evidenceJumpBlock(ctx,snapshot)||ctx.previewDigest!==digest)throw Error('候補の版が変わりました。')
        rules.push(ctx.rule)
        const card=document.createElement('section'), heading=document.createElement('strong')
        heading.textContent=id+' · '+rulePriorityLabel(ctx.rule);card.append(heading)
        const output=outputId?ruleOutputEvidence(ctx.rule,outputId):null
        const value=document.createElement('pre')
        value.textContent=output?outputId+' · '+valueLabel(output.expectation):
          outputId?outputId+' · この規則に期待値なし':JSON.stringify(ctx.rule.expectations,null,2)
        card.append(value)
        const relevant=output?new Set([...output.sourceAnchorRefs,...output.priorityAnchorRefs]):null
        for(const [anchorId,anchor] of Object.entries(ctx.anchors)){
          if(relevant&&!relevant.has(anchorId))continue
          const label=document.createElement('button');label.type='button';label.textContent=anchorId+' · 原文へ'
          label.disabled=!anchor.artifact||!anchor.span||!!evidenceJumpBlock(lastData,snapshot)
          label.onclick=()=>jumpFromRule(anchor);card.append(label)
          if(anchor.excerpt!==undefined){const pre=document.createElement('pre');pre.textContent=anchor.excerpt;card.append(pre)}
        }
        if(ctx.unresolved.length){
          const missing=document.createElement('p')
          missing.textContent='根拠未解決 · '+ctx.unresolved.join(', ');card.append(missing)
        }
        const review=document.createElement('button');review.textContent='規則をレビュー'
        review.onclick=()=>{compareDialog.close();openRuleReview(id)};card.append(review);cards.append(card)
      }catch(error){if(ticket!==compareTicket)return;status.textContent=id+' · '+error.message;return}
    }
    status.textContent=(ids.length>8?'先頭8件を表示しています。':'')+
      (conflict?priorityWarning(rules):'規則と優先順位の根拠を比較してください。根拠のない順位では競合を解消しません。')
  }
  const ruleEl=name=>ruleDialog.querySelector('[data-'+name+']')
  let ruleContext=null,ruleTicket=0
  ruleDialog.addEventListener('close',()=>{ruleTicket++;ruleContext=null})
  ruleEl('close').onclick=()=>ruleDialog.close()
  async function openRuleReview(id){
    const ticket=++ruleTicket
    ruleContext=null
    ruleEl('rule').replaceChildren();ruleEl('anchors').replaceChildren()
    ruleEl('reviewer').value=ruleEl('reason').value=''
    ruleEl('approve').disabled=ruleEl('reject').disabled=true
    ruleEl('message').textContent='読み込み中…'
    ruleDialog.showModal()
    try{
      const query=new URLSearchParams({snapshot:snapshot.snapshotId,rule:id})
      if(draftView.checked&&draftRevision)query.set('draft',String(draftRevision))
      const response=await request('/api/v1/decision-rule-review?'+query,{headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('規則を取得できません。')
      const ctx=await response.json()
      if(!ruleDialog.open||ticket!==ruleTicket)return
      if(evidenceJumpBlock(ctx,snapshot)||ctx.previewDigest!==digest)throw Error('候補の版が変わりました。')
      const blocked=evidenceJumpBlock(ctx,snapshot)
      if(blocked)throw Error(blocked)
      ruleContext=ctx
      const pre=document.createElement('pre');pre.textContent=JSON.stringify(ctx.rule,null,2);ruleEl('rule').append(pre)
      for(const [id,anchor] of Object.entries(ctx.anchors)){
        const item=document.createElement('div')
        const b=document.createElement('button');b.textContent=id+' · 原文へ'
        b.disabled=!anchor.artifact||!anchor.span||!!evidenceJumpBlock(lastData,snapshot)
        b.onclick=()=>jumpFromRule(anchor)
        item.append(b)
        if(anchor.excerpt!==undefined){
          const pre=document.createElement('pre');pre.textContent=anchor.excerpt;item.append(pre)
        }else if(anchor.excerptUnavailable){
          const note=document.createElement('small');note.textContent='抜粋を取得できません。原文を確認してください。';item.append(note)
        }
        ruleEl('anchors').append(item)
      }
      if(Object.keys(ctx.anchors).length>12){
        const note=document.createElement('p');note.textContent='抜粋は先頭12件までです。残りは原文へ移動して確認できます。';ruleEl('anchors').append(note)
      }
      ruleEl('message').textContent=ctx.review?ctx.review.decision+' · '+ctx.review.reviewer+' · '+ctx.review.reason:'未レビュー'
      if(ctx.unresolved.length)ruleEl('message').textContent+=' · 根拠未解決 '+ctx.unresolved.join(', ')
      ruleEl('approve').disabled=!!ctx.unresolved.length||!ctx.rule.sourceAnchorRefs.length||
        Object.values(ctx.rule.expectations).some(v=>!v.sourceAnchorRefs.length)
      ruleEl('reject').disabled=false
    }catch(error){if(ticket===ruleTicket)ruleEl('message').textContent=error.message}
  }
  async function submitRule(decision){
    if(!ruleContext)return
    const reviewer=ruleEl('reviewer').value.trim(),reason=ruleEl('reason').value.trim()
    if(!reviewer||!reason){ruleEl('message').textContent='確認者と理由を入力してください。';return}
    const ctx=ruleContext
    ruleEl('approve').disabled=ruleEl('reject').disabled=true
    try{
      const response=await request('/api/v1/decision-rule-review',{method:'POST',headers:{
        'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshotId:snapshot.snapshotId,previewDigest:ctx.previewDigest,
          draftRevision:ctx.draftRevision,ruleId:ctx.rule.id,revision:ctx.review?.revision||0,decision,reviewer,reason})})
      if(!response.ok)throw Error(response.status===409?'版が変わりました。開き直してください。':'候補レビューを保存できません。')
      ruleDialog.close();reviewDigest=null;page(0n)
    }catch(error){ruleEl('message').textContent=error.message}
    finally{ruleEl('approve').disabled=!!ctx.unresolved.length||!ctx.rule.sourceAnchorRefs.length||
      Object.values(ctx.rule.expectations).some(v=>!v.sourceAnchorRefs.length);ruleEl('reject').disabled=false}
  }
  ruleEl('approve').onclick=()=>submitRule('approved')
  ruleEl('reject').onclick=()=>submitRule('rejected')
  const matrixHistory=[]
  let matrixStart=0n
  const matrixNav=dialog.querySelector('[data-matrix-nav]')
  const matrixStopButton=dialog.querySelector('[data-matrix-stop]')
  const matrixPrev=dialog.querySelector('[data-matrix-prev]'),matrixNext=dialog.querySelector('[data-matrix-next]')
  const axisNav=dialog.querySelector('[data-axis-nav]')
  let rowOffset=0,colOffset=0
  for(const [name,dr,dc] of [['row-prev',-32,0],['row-next',32,0],['col-prev',0,-32],['col-next',0,32]]){
    dialog.querySelector('[data-'+name+']').onclick=()=>{
      rowOffset=Math.max(0,rowOffset+dr);colOffset=Math.max(0,colOffset+dc)
      if(lastData&&matrixData)renderRows(lastData,offset)
    }
  }
  const axisSelect=dialog.querySelector('[data-axis]'), valueInput=dialog.querySelector('[data-value]')
  const filters=new Map(), widths=new Map(), selected=new Map()
  let partitions={}, pivot=null, axisSignature=null, retainedCell=null
  let resumeMatrix=null, matrixSelection=null, matrixRestore=null, matrixRestoreFocus=false
  const table=dialog.querySelector('table'), cols=table.querySelector('colgroup')
  function suggestions(){
    const term=valueInput.value.toLocaleLowerCase(),matches=[]
    for(const value of partitions[axisSelect.value]||[]){
      if(value.toLocaleLowerCase().includes(term))matches.push(value)
      if(matches.length===100)break
    }
    dialog.querySelector('#decision-values').replaceChildren(...matches.map(value=>{
      const option=document.createElement('option');option.value=value;return option
    }))
  }
  function options(){
    valueInput.value=''
    valueInput.setCustomValidity('')
    suggestions()
  }
  function filterLabels(){
    const box=dialog.querySelector('[data-filters]');box.replaceChildren()
    for(const [axis,value] of filters){
      const chip=document.createElement('button');chip.textContent=axis+' = '+value+' ×'
      chip.onclick=()=>{filters.delete(axis);filterLabels();page(0n)};box.append(chip)
    }
    dialog.querySelector('[data-clear]').disabled=!filters.size
  }
  axisSelect.onchange=options
  dialog.querySelector('[data-add]').onclick=()=>{
    const axis=axisSelect.value,value=valueInput.value
    if(!(partitions[axis]||[]).includes(value)){valueInput.setCustomValidity('区分を一覧から選択してください。');valueInput.reportValidity();return}
    valueInput.setCustomValidity('');filters.set(axis,value);filterLabels();page(0n)
  }
  valueInput.oninput=()=>{valueInput.setCustomValidity('');suggestions()}
  dialog.querySelector('[data-clear]').onclick=()=>{filters.clear();filterLabels();page(0n)}
  function columnWidths(){
    let total=0
    for(const [i,col] of [...cols.children].entries()){
      const width=widths.get(i)||150;col.style.width=width+'px';total+=width
    }
    table.style.width=total+'px'
    table.style.setProperty('--decision-id-width',(widths.get(0)||150)+'px')
  }
  function resizeHandle(th,i){
    const handle=document.createElement('span')
    handle.className='decision-resize';handle.tabIndex=0;handle.setAttribute('role','separator')
    handle.setAttribute('aria-label',th.textContent+' 列幅');handle.setAttribute('aria-orientation','vertical')
    function width(value){widths.set(i,Math.max(80,Math.min(600,value)));columnWidths()}
    handle.onpointerdown=event=>{
      const start=event.clientX,original=widths.get(i)||150
      handle.setPointerCapture(event.pointerId)
      handle.onpointermove=e=>width(original+e.clientX-start)
      handle.onlostpointercapture=()=>{handle.onpointermove=null}
    }
    handle.onkeydown=event=>{
      if(!['ArrowLeft','ArrowRight'].includes(event.key))return
      event.preventDefault();width((widths.get(i)||150)+(event.key==='ArrowRight'?16:-16))
    }
    th.append(handle)
  }
  function selectCell(td,row,col,event,show,conditionRow){
    const key=row+':'+col
    if(event.shiftKey&&pivot){
      selected.clear()
      for(let r=Math.min(row,pivot.row);r<=Math.max(row,pivot.row);r++)
        for(let c=Math.min(col,pivot.col);c<=Math.max(col,pivot.col);c++){
          const element=body.rows[r]?.cells[c]
          if(element)selected.set(r+':'+c,element)
        }
    }else{
      if(!event.ctrlKey&&!event.metaKey)selected.clear()
      if((event.ctrlKey||event.metaKey)&&selected.has(key))selected.delete(key)
      else selected.set(key,td)
      pivot={row,col}
    }
    for(const cell of body.querySelectorAll('td'))cell.setAttribute('aria-selected','false')
    for(const cell of selected.values())cell.setAttribute('aria-selected','true')
    if(selected.size===1&&selected.has(key)){
      conditionSync.publish(lastData,conditionRow)
      detailOrigin=td
      show()
      retainedCell={id:td.parentElement.dataset.caseId,col,
        outputId:td.querySelector('button[data-output-id]')?.dataset.outputId||null,
        context:decisionSelectionContext(lastData)}
    }
    else{
      conditionSync.clear()
      detailOrigin=null
      retainedCell=null
      detail.replaceChildren()
      const summary=document.createElement('strong');summary.textContent=selected.size+' セル選択中';detail.append(summary)
    }
  }
  const size=20n
  // Reopening the table resumes the same page, filters, and cell or matrix selection.
  function leaveForSource(){
    button.dataset.resumeCombination='1'
    resumeMatrix=matrixToggle.checked?{matrixStart,rowOffset,colOffset,cell:matrixSelection}:null
    dialog.close()
  }
  function jumpToEvidence(target,sourcePage=lastData,row=null){
    if(!lastData||sourcePage?.previewDigest!==lastData.previewDigest||
      sourcePage?.reviewDigest!==lastData.reviewDigest)return
    const detail=decisionEvidenceTarget(sourcePage,snapshot,target,row)
    if(!detail)return
    leaveForSource()
    window.dispatchEvent(new CustomEvent('sael:source-jump',{detail}))
  }
  // These links belong to the requirement sharing the source anchor.
  // They do not establish cell-specific verification coverage.
  function patternLinks(parent,anchorId,data,patterns,row=null){
    for(const link of patterns?.[anchorId]||[]){
      const button=document.createElement('button')
      button.textContent=link.patternId+(link.checkpointId?' / '+link.checkpointId:'')+
        ' · 同じ原文の要求に関連 · '+relatedReviewLabel(link.reviewState)+' · 検証パタンへ'
      button.disabled=!!evidenceJumpBlock(data,snapshot)||!link.patternId||!link.requirementId
      button.onclick=()=>{
        if(!lastData||data.previewDigest!==lastData.previewDigest||data.reviewDigest!==lastData.reviewDigest||
            evidenceJumpBlock(data,snapshot))return
        leaveForSource()
        openPattern(link.patternId,link.requirementId,link.checkpointId,decisionConditionSelection(data,snapshot,row))
      }
      parent.append(button)
    }
  }
  function rowEvidence(row,data){
    evidenceRow=row
    detail.replaceChildren()
    const title=document.createElement('strong')
    const states=[...new Set(row.cells.map(cell=>stateLabels[cell.specificationState]||cell.specificationState))]
    title.textContent='ケース '+row.id+' · '+states.join(' / ')
    detail.append(title)
    const blocked=evidenceJumpBlock(lastData,snapshot)
    if(blocked){
      const notice=document.createElement('p');notice.setAttribute('role','alert');notice.textContent=blocked;detail.append(notice)
    }
    const ids=[...new Set(row.cells.flatMap(cell=>cell.expectationCandidates.flatMap(value=>value.sourceAnchorRefs)))]
    if(!ids.length){
      const none=document.createElement('p');none.textContent='根拠未解決 · この行には原文アンカーがありません';detail.append(none);return
    }
    for(const id of ids){
      const anchor=data.anchors[id], link=document.createElement('button')
      const linkState=evidenceLinkState(id,anchor,blocked)
      link.textContent=linkState.text;link.disabled=linkState.disabled
      link.onclick=()=>{
        jumpToEvidence({artifact:anchor.artifact,hash:anchor.hash,span:anchor.span,search:true},data,row)
      }
      detail.append(link)
      patternLinks(detail,id,data,data.relatedPatterns,row)
      for(const item of data.relatedLinks[id]?.items||[]){
        const source=document.createElement('button')
        source.textContent=relatedLinkLabel(item)
        source.disabled=!!blocked
        source.onclick=()=>{
          jumpToEvidence({artifact:item.artifact,hash:item.hash,span:item.span,relatedIds:[item.requirementId],search:true},data,row)
        }
        detail.append(source)
      }
    }
  }
  function inspect(cell,anchors,relatedLinks,row,relatedPatterns){
    evidenceRow=row
    detail.replaceChildren()
    const title=document.createElement('strong')
    title.textContent=cell.outputId+' · '+(stateLabels[cell.specificationState]||cell.specificationState)+(gapLabel(cell)?' · '+gapLabel(cell):'')
    detail.append(title)
    if(cell.verificationState){
      const verification=document.createElement('p')
      verification.textContent='検証: '+(verificationLabels[cell.verificationState]||cell.verificationState)
      detail.append(verification)
    }
    if(cell.specificationState==='unknown'&&cell.matchedRuleIds?.length===0){
      const note=document.createElement('p')
      note.textContent='この出力に一致する規則はありません。仕様欠落の確定には原文確認が必要です。'
      detail.append(note)
    }
    if(cell.specificationState==='conflict'){
      const note=document.createElement('p')
      note.textContent='期待値が競合しています。適用規則と優先順位の根拠を比較してください。'
      detail.append(note)
    }
    if(cell.candidateConflict){
      const note=document.createElement('p')
      note.textContent='未承認の規則を含む候補間で期待値が競合しています。規則と優先順位の根拠を確認してください。'
      detail.append(note)
    }
    for(const basis of cell.candidateBasis||[]){
      if(!basis.sourceBasis||basis.reviewed)continue
      const source=basis.sourceBasis, note=document.createElement('p')
      note.textContent=basis.ruleId+' · '+(source.specification?.length?'仕様根拠はレビュー待ち':'出力の仕様根拠は未確認')+
        (source.rtl?.length?' · RTLは参考情報':'')+(source.unresolved?.length?' · 未取得・未解決の根拠あり':'')
      detail.append(note)
    }
    const blocked=evidenceJumpBlock(lastData,snapshot)
    if(blocked){
      const notice=document.createElement('p');notice.setAttribute('role','alert');notice.textContent=blocked;detail.append(notice)
    }
    const sourcePage=lastData
    const evidenceJump=target=>jumpToEvidence(target,sourcePage,row)
    if(row){
      if(recordSource(lastData?.sourceKind)){
        const conditions=document.createElement('pre')
        conditions.textContent=row.id+' · '+JSON.stringify(row.selections,null,2)
        detail.append(conditions)
      }else{
      const caseDigest=digest,caseDraftRevision=draftView.checked?(draftRevision||0):0
      const conditions=document.createElement('dl')
      conditions.setAttribute('aria-label','選択ケースの全条件')
      conditions.style.cssText='position:sticky;top:0;background:Canvas;color:CanvasText;z-index:2;border:1px solid GrayText;padding:.5rem;max-height:35vh;overflow:auto'
      const caption=document.createElement('dt');caption.textContent='選択ケース · '+row.id
      conditions.append(caption)
      for(const [axis,value] of Object.entries(row.selections||{})){
        const name=document.createElement('dt'),condition=document.createElement('dd')
        name.textContent=axis;condition.textContent=String(value)
        conditions.append(name,condition)
      }
      detail.append(conditions)
      const form=document.createElement('form'), heading=document.createElement('strong')
      heading.textContent='ケースの手動判定 · '+row.id;form.append(heading)
      const evaluation=document.createElement('small')
      evaluation.textContent='評価版 '+(row.evaluationDigest||'未取得');form.append(evaluation)
      const fields={applicability:['unknown','applicable','excluded'],
        reachability:['unknown','reachable','unreachable'],stimulusLegality:['unknown','allowed','forbidden']}
      const labels={applicability:'適用範囲',reachability:'到達可能性',stimulusLegality:'刺激合法性'}
      const values={}, prior=row.classificationReview
      for(const [key,options] of Object.entries(fields)){
        const label=document.createElement('label'), select=document.createElement('select')
        label.textContent=labels[key]+' ';for(const value of options)select.add(new Option(value,value))
        select.value=row[key]||'unknown';values[key]=select;label.append(select);form.append(label)
      }
      function input(labelText,value,limit){
        const label=document.createElement('label'), field=document.createElement('input')
        label.textContent=labelText+' ';field.value=value||'';field.maxLength=limit
        label.append(field);form.append(label);return field
      }
      const refs=input('根拠 Anchor ID（カンマ区切り）',prior?.anchorRefs?.join(',')||'',4096)
      for(const id of prior?.anchorRefs||[]){
        const anchor=anchors[id]
        if(!anchor)continue
        const link=document.createElement('button');link.type='button';link.textContent=id+' · 原文へ'
        link.disabled=!!blocked
        link.onclick=()=>evidenceJump({artifact:anchor.artifact,hash:anchor.hash,span:anchor.span,search:true})
        form.append(link)
      }
      const reviewer=input('確認者',prior?.reviewer,100),reason=input('判定理由',prior?.reason,2000)
      const save=document.createElement('button'), message=document.createElement('p')
      save.type='submit';save.textContent='原文確認後に承認して記録';save.disabled=!!blocked;message.setAttribute('role','status')
      form.append(save,message);detail.append(form)
      form.onsubmit=async event=>{
        event.preventDefault()
        if(evidenceJumpBlock(lastData,snapshot)||caseDigest!==digest||
          caseDraftRevision!==(draftView.checked?(draftRevision||0):0)){
          message.textContent='評価版が変更されています。ケースを再選択してください。';save.disabled=true;return
        }
        save.disabled=true
        try{
          const response=await request('/api/v1/decision-case-review',{method:'POST',headers:{
            'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
            body:JSON.stringify({snapshotId:snapshot.snapshotId,previewDigest:caseDigest,
              draftRevision:caseDraftRevision,selections:row.selections,
              revision:prior?.revision||0,applicability:values.applicability.value,
              reachability:values.reachability.value,stimulusLegality:values.stimulusLegality.value,
              anchorRefs:refs.value.split(',').map(s=>s.trim()).filter(Boolean),reviewer:reviewer.value,reason:reason.value})})
          if(!response.ok)throw Error(response.status===409?'版が変わりました。再表示してください。':'根拠・確認者・理由を確認してください。')
          reviewDigest=null;page(0n)
        }catch(error){message.textContent=error.message;save.disabled=false}
      }
      }
    }
    if((cell.matchedRuleIds||[]).length){
      const compare=document.createElement('button');compare.textContent='この出力の規則・根拠を比較'
      compare.onclick=()=>{
        if(!recordSource(lastData?.sourceKind)){
          compareRules(cell.matchedRuleIds,cell.outputId,cell.specificationState==='conflict'||cell.candidateConflict);return
        }
        const cards=compareDialog.querySelector('[data-cards]'), status=compareDialog.querySelector('[data-status]')
        cards.replaceChildren();status.textContent=cell.outputId+' · 登録規則'
        for(const basis of cell.candidateBasis||[]){
          const card=document.createElement('section'), title=document.createElement('strong'), value=document.createElement('p')
          title.textContent=basis.ruleId+' · '+(basis.reviewed?'承認済み':'未承認')
          value.textContent=valueLabel(basis.value);card.append(title,value)
          const sourceGroups=basis.sourceBasis?Object.entries(basis.sourceBasis):[['',basis.value.sourceAnchorRefs||[]]]
          const sourceLabels={specification:'取得済み出力仕様',ruleSpecification:'規則の仕様',rtl:'RTL参考（仕様未確定）',unresolved:'未取得・未解決',other:'その他の根拠'}
          for(const [group,ids] of sourceGroups)for(const id of ids){
            const anchor=lastData.anchors[id], link=document.createElement('button')
            link.textContent=(sourceLabels[group]?sourceLabels[group]+' · ':'')+id+' · 原文へ';link.disabled=!anchor
            link.onclick=()=>jumpFromRule(anchor);card.append(link)
          }
          cards.append(card)
        }
        compareDialog.showModal()
      };detail.append(compare)
    }
    for(const id of recordSource(lastData?.sourceKind)?[]:cell.matchedRuleIds||[]){
      const button=document.createElement('button')
      button.textContent=id+' · 規則をレビュー'
      button.onclick=()=>openRuleReview(id)
      detail.append(button)
    }
    for(const value of cell.expectationCandidates){
      const p=document.createElement('p')
      p.textContent=(cell.specificationState==='unknown'&&cell.matchedRuleIds?.length?'参考候補（仕様未判定） · ':'')+valueLabel(value)
      detail.append(p)
      for(const id of value.sourceAnchorRefs){
        const link=document.createElement('button'), anchor=anchors[id]
        const linkState=evidenceLinkState(id,anchor,blocked)
        link.textContent=linkState.text
        link.disabled=linkState.disabled
        link.onclick=()=>evidenceJump({artifact:anchor.artifact,hash:anchor.hash,span:anchor.span,search:true})
        detail.append(link)
        patternLinks(detail,id,lastData,relatedPatterns,row)
        const related=relatedLinks[id]
        if(related?.total){
          const heading=document.createElement('p')
          heading.textContent='同じ原文根拠を持つ要求の関連候補 · '+related.total+' 件'
          detail.append(heading)
          for(const item of related.items){
            const source=document.createElement('button')
            source.textContent=relatedLinkLabel(item)
            source.disabled=!!blocked
            source.onclick=()=>evidenceJump({
              artifact:item.artifact,hash:item.hash,span:item.span,relatedIds:[item.requirementId],search:true})
            detail.append(source)
          }
          if(related.total>related.items.length){
            const more=document.createElement('small')
            more.textContent='先頭 '+related.items.length+' 件を表示しています。'
            detail.append(more)
          }
        }
      }
    }
  }
  function renderRows(data,start){
    transpose.disabled=!matrixToggle.checked||!matrixData
    head.replaceChildren();body.replaceChildren();cols.replaceChildren();detail.replaceChildren()
    detailOrigin=null
    table.classList.toggle('decision-case-table',!(matrixToggle.checked&&data.axes.length>=2&&data.outputs.length>=1))
    axisNav.hidden=true
    selected.clear();pivot=null
    const visible=data.rows
    const range=data.rows.length?(start+1n)+'–'+(start+BigInt(data.rows.length)):'0'
    status.textContent=gapsOnly.checked||search?
      data.title+' · 一致 '+visible.length+' 行 / 走査 '+data.scanned+' 行（全 '+data.total+' 件中、開始位置 '+start+'）':
      data.title+' · '+range+' / '+data.total
    if(data.totalAll!==undefined&&data.totalAll!==data.total)
      status.textContent+=' · 条件固定前の全組合せ '+data.totalAll+' 件'
    if(matrixToggle.checked&&data.axes.length>=2&&data.outputs.length>=1){
      if(!matrixData){status.textContent='フィルタ範囲を集計中…'+(matrixRun.snapshot()?' · '+describeEvaluation(matrixRun.snapshot()):'');return}
      const rAxis=matrixRow.value||data.axes[0]
      const cAxis=matrixCol.value||data.axes[1]
      const out=matrixOutput.value||data.outputs[0]
      const {cells,start:matrixFrom,scanned,total,complete}=matrixData
      // Bound the DOM even when an axis has thousands of partitions.
      const rowValues=matrixData.rowValues.slice(rowOffset,rowOffset+32)
      const colValues=matrixData.colValues.slice(colOffset,colOffset+32)
      axisNav.hidden=matrixData.rowValues.length<=32&&matrixData.colValues.length<=32
      dialog.querySelector('[data-row-prev]').disabled=rowOffset===0
      dialog.querySelector('[data-col-prev]').disabled=colOffset===0
      dialog.querySelector('[data-row-next]').disabled=rowOffset+32>=matrixData.rowValues.length
      dialog.querySelector('[data-col-next]').disabled=colOffset+32>=matrixData.colValues.length
      status.textContent='集計範囲 '+(scanned>matrixFrom?(matrixFrom+1n)+'–'+scanned:'なし')+' / '+total+' 行'+
        (matrixFrom===0n&&complete?'':' · 部分集計')+' · '+describeEvaluation(matrixRun.snapshot())+
        (data.totalAll!==undefined&&data.totalAll!==data.total?' · 条件固定前の全組合せ '+data.totalAll+' 件':'')+
        (!axisNav.hidden?' · 行軸 '+(rowOffset+1)+'–'+(rowOffset+rowValues.length)+' / '+matrixData.rowValues.length+
          '、列軸 '+(colOffset+1)+'–'+(colOffset+colValues.length)+' / '+matrixData.colValues.length:'')
      const header=document.createElement('tr')
      const corner=document.createElement('th');corner.textContent=rAxis+' \\ '+cAxis;corner.scope='col'
      cols.append(document.createElement('col'));header.append(corner)
      for(const val of colValues){
        cols.append(document.createElement('col'))
        const th=document.createElement('th');th.textContent=val;th.scope='col';header.append(th)
      }
      columnWidths();head.append(header)
      for(const rVal of rowValues){
        const tr=document.createElement('tr')
        const rh=document.createElement('th');rh.textContent=rVal;rh.scope='row';tr.append(rh)
        for(const cVal of colValues){
          const td=document.createElement('td')
          const bucket=cells.get(rVal+'\0'+cVal)
          if(!bucket){td.textContent='—';tr.append(td);continue}
          if(gapsOnly.checked&&!bucket.gapCount){td.textContent='不足なし';tr.append(td);continue}
          const btn=document.createElement('button')
          btn.type='button'
          btn.textContent=bucket.count+' 件'+(bucket.gapCount?'（不足 '+bucket.gapCount+'）':'')
          btn.setAttribute('aria-label',rAxis+'='+rVal+' × '+cAxis+'='+cVal+' · '+out+' · '+btn.textContent)
          btn.setAttribute('aria-controls',detail.id);btn.setAttribute('aria-expanded','false')
          btn.dataset.key=JSON.stringify([rVal,cVal])
          btn.onclick=()=>{
            conditionSync.clear()
            if(detailOrigin?.hasAttribute('aria-expanded'))detailOrigin.setAttribute('aria-expanded','false')
            detailOrigin=btn;btn.setAttribute('aria-expanded','true')
            matrixSelection=btn.dataset.key
            detail.replaceChildren()
            const heading=document.createElement('strong')
            heading.tabIndex=-1
            heading.textContent=rAxis+'='+rVal+' × '+cAxis+'='+cVal+' · '+out+'（'+bucket.count+' 件）'
            detail.append(heading)
            const summary=document.createElement('p')
            summary.textContent=Object.entries(bucket.states).map(([k,v])=>(stateLabels[k]||k)+': '+v).join(' / ')
            detail.append(summary)
            const drill=document.createElement('button');drill.type='button';drill.textContent='構成条件を個別に表示'
            drill.onclick=()=>{
              matrixReturn={filters:new Map(filters),matrixStart,rowOffset,colOffset,cell:matrixSelection}
              filters.set(rAxis,rVal);filters.set(cAxis,cVal);matrixToggle.checked=false
              retainedCell=null;filterLabels();page(0n)
            }
            detail.append(drill)
            const first=bucket.first
            if(first){
              const open=document.createElement('button');open.textContent='先頭セルの根拠を表示'
              open.onclick=()=>inspect(first,bucket.anchors,bucket.relatedLinks,bucket.row,bucket.relatedPatterns)
              detail.append(open)
            }
          }
          td.append(btn);tr.append(td)
        }
        body.append(tr)
      }
      const matrixButtons=[]
      for(const [r,row] of [...body.rows].entries())for(const [c,td] of [...row.cells].entries()){
        if(c===0)continue
        const btn=td.querySelector('button')
        if(!btn)continue
        matrixButtons.push({row:r,col:c,button:btn})
        btn.onkeydown=event=>{
          if(event.key==='Enter'||event.key===' '){
            event.preventDefault();btn.click();detail.querySelector('strong')?.focus();return
          }
          if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(event.key))return
          event.preventDefault()
          decisionMatrixDestination(matrixButtons,{row:r,col:c},event.key,event.ctrlKey||event.metaKey)?.button.focus()
        }
      }
      rovingFocus(body,'td > button')
      if(matrixRestore){
        const target=[...body.querySelectorAll('td > button')].find(item=>item.dataset.key===matrixRestore)
        matrixRestore=null
        target?.click()
        if(matrixRestoreFocus){(target||matrixToggle).focus();matrixRestoreFocus=false}
      }
      return
    }
    const header=document.createElement('tr')
    for(const [i,label] of ['ケース ID','仕様の記述状態',...data.axes,...data.outputs].entries()){
      const col=document.createElement('col');cols.append(col)
      const th=document.createElement('th');th.textContent=label;th.scope='col';header.append(th);resizeHandle(th,i)
    }
    columnWidths()
    head.append(header)
    for(const row of visible){
      const tr=document.createElement('tr')
      tr.dataset.caseId=row.id
      const id=document.createElement('td'),state=document.createElement('td')
      id.textContent=displayCaseId(row.id);id.title=row.id
      id.setAttribute('aria-label',row.id)
      id.className='decision-case-id'
      const display=decisionRowDisplay(row,data.axes)
      state.textContent=display.rowState
      tr.append(id,state)
      for(const value of display.axes){
        const td=document.createElement('td');td.textContent=value;tr.append(td)
      }
      for(const cell of display.cells){
        const td=document.createElement('td'), action=document.createElement('button')
        action.textContent=cell.text
        action.dataset.outputId=cell.outputId
        action.dataset.specificationState=cell.state
        if(cell.expectationKind)action.dataset.expectationKind=cell.expectationKind
        if(cell.valueType)action.dataset.valueType=cell.valueType
        action.setAttribute('aria-label',cell.outputId+' · '+cell.text)
        td.append(action);tr.append(td)
      }
      body.append(tr)
    }
    for(const [r,row] of [...body.rows].entries())for(const [c,td] of [...row.cells].entries()){
      td.setAttribute('aria-selected','false')
      const action=td.querySelector('button')
      if(action)action.tabIndex=-1
      const show=()=>c<2?rowEvidence(visible[r],data):
        c<data.axes.length+2?(detail.textContent=data.axes[c-2]+' = '+visible[r].selections[data.axes[c-2]]):
        inspect(visible[r].cells[c-data.axes.length-2],data.anchors,data.relatedLinks,visible[r],data.relatedPatterns)
      td.onclick=event=>selectCell(td,r,c,event,show,visible[r])
      td.onkeydown=event=>{
        if(event.key==='Enter'||event.key===' '){event.preventDefault();selectCell(td,r,c,event,show,visible[r]);return}
        const move={ArrowLeft:[0,-1],ArrowRight:[0,1],ArrowUp:[-1,0],ArrowDown:[1,0]}[event.key]
        if(!move)return
        event.preventDefault()
        const target=body.rows[r+move[0]]?.cells[c+move[1]]
        if(target){target.focus();if(event.shiftKey)target.onclick(event)}
      }
    }
    rovingFocus(body,'td')
    if(retainedCell){
      const row=[...body.rows].find(row=>row.dataset.caseId===retainedCell.id)
      const output=retainedCell.outputId&&row?[...row.querySelectorAll('button[data-output-id]')]
        .find(button=>button.dataset.outputId===retainedCell.outputId):null
      const cell=decisionSelectionContext(data)&&decisionSelectionContext(data)===retainedCell.context
        ?retainedCell.outputId?output?.closest('td'):row?.cells[retainedCell.col]:null
      if(cell)cell.click()
      else{
        const notice=document.createElement('p')
        notice.textContent='選択したケース '+retainedCell.id+' は現在の版・フィルタ・ページで復元できません。対象を再選択してください。'
        detail.replaceChildren(notice)
      }
    }
  }
  const history=[]
  let matrixReturn=null
  const returnMatrix=document.createElement('button');returnMatrix.type='button';returnMatrix.textContent='集約マトリクスに戻る';returnMatrix.hidden=true
  matrixToggle.parentElement.after(returnMatrix)
  returnMatrix.onclick=()=>{
    if(!matrixReturn)return
    filters.clear();for(const [axis,value] of matrixReturn.filters)filters.set(axis,value)
    const saved=matrixReturn;matrixToggle.checked=true;matrixReturn=null;matrixRestoreFocus=true;filterLabels();page(0n,saved)
  }
  async function page(start,restoreMatrix=null){
    resetScan();scanStart.disabled=true
    transpose.disabled=true
    returnMatrix.hidden=!matrixReturn||matrixToggle.checked
    if(start===0n)history.length=0
    controller?.abort()
    matrixController?.abort();matrixStop?.abort();matrixData=null
    matrixStart=0n;matrixHistory.length=0;rowOffset=colOffset=0
    matrixSelection=null;matrixRestore=restoreMatrix?.cell??null
    if(!matrixRestore&&matrixRestoreFocus){matrixToggle.focus();matrixRestoreFocus=false}
    if(restoreMatrix){matrixStart=restoreMatrix.matrixStart;rowOffset=restoreMatrix.rowOffset;colOffset=restoreMatrix.colOffset}
    matrixNav.hidden=!matrixToggle.checked
    const active=controller=new AbortController()
    status.textContent='候補を読み込み中…'
    head.replaceChildren();body.replaceChildren();cols.replaceChildren();detail.replaceChildren()
    selected.clear();pivot=null;lastData=null;updateSharedButton()
    prev.disabled=next.disabled=true
    try{
      const query=new URLSearchParams({snapshot:snapshot.snapshotId,start:String(start),size:String(size)})
      bindTable(query)
      if(draftView.checked&&draftRevision)query.set('draft',String(draftRevision))
      if(filters.size)query.set('filter',JSON.stringify(Object.fromEntries(filters)))
      if(gapsOnly.checked)query.set('gaps','1')
      if(search)query.set('q',search)
      const response=await requestDecisionPage(query,{
        signal:active.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('候補を取得できません。表示版を確認してください。')
      const data=await response.json()
      if(active.signal.aborted)return
      if(evidenceJumpBlock(data,snapshot)||digest&&digest!==data.previewDigest||
        reviewDigest&&reviewDigest!==data.reviewDigest)
        throw Error('候補の版が変わりました。閉じて開き直してください。')
      digest=data.previewDigest
      reviewDigest=data.reviewDigest
      if(recordSource(data.sourceKind)){
        canonicalTable=data.tableId;tablePicker.hidden=false
        if(!tablesStarted){tablesStarted=true;loadTables()}
      }
      draftView.disabled=false
      dialog.querySelector('[data-edit]').disabled=false
      dialog.querySelector('[data-diff]').disabled=false
      partitions=data.partitions
      lastData=data
      scanStart.disabled=false
      scanStatus.textContent='対象 '+data.total+' 件 · 評価済み なし · 未評価 '+(data.total==='0'?'なし':'1–'+data.total)
      updateSharedButton()
      const signature=JSON.stringify([data.axes,data.outputs])
      if(axisSignature!==signature){
        axisSignature=signature
        const makeOpts=list=>list.map(item=>{const o=document.createElement('option');o.value=item;o.textContent=item;return o})
        axisSelect.replaceChildren(...makeOpts(data.axes))
        matrixRow.replaceChildren(...makeOpts(data.axes))
        matrixCol.replaceChildren(...makeOpts(data.axes))
        if(data.axes.length>1)matrixCol.value=data.axes[1]
        matrixOutput.replaceChildren(...makeOpts(data.outputs))
        options()
      }
      filterLabels()
      offset=start;following=data.next
      renderRows(data,start)
      prev.disabled=matrixToggle.checked||!history.length;next.disabled=matrixToggle.checked||following===null
      if(matrixToggle.checked&&data.axes.length>=2&&data.outputs.length)loadMatrix(data,active)
    }catch(error){if(!active.signal.aborted)status.textContent=error.message}
  }
  async function loadMatrix(data,pageController){
    matrixController?.abort()
    matrixPrev.disabled=matrixNext.disabled=true
    const active=matrixController=new AbortController()
    matrixStop?.abort()
    const stop=matrixStop=new AbortController()
    const runId=matrixRun.begin(data.total,matrixStart)
    matrixStopButton.disabled=false
    status.textContent='フィルタ範囲を集計中… · '+describeEvaluation(matrixRun.snapshot())
    matrixStopButton.onclick=()=>{
      if(!matrixRun.stop(runId))return
      stop.abort();matrixStopButton.disabled=true
    }
    const rowAxis=matrixRow.value||data.axes[0],colAxis=matrixCol.value||data.axes[1]
    const outputId=matrixOutput.value||data.outputs[0]
    const selectedFilters=new Map(filters),gaps=gapsOnly.checked,querySearch=search,expectedDigest=digest,expectedReview=reviewDigest
    try{
      const result=await collectDecisionMatrix(async cursor=>{
        const query=new URLSearchParams({snapshot:snapshot.snapshotId,start:String(cursor),size:'100'})
        bindTable(query)
        if(draftView.checked&&draftRevision)query.set('draft',String(draftRevision))
        if(selectedFilters.size)query.set('filter',JSON.stringify(Object.fromEntries(selectedFilters)))
        if(gaps)query.set('gaps','1')
        if(querySearch)query.set('q',querySearch)
        const response=await requestDecisionPage(query,{
          signal:AbortSignal.any([active.signal,stop.signal]),headers:{'X-SAEL-Session':snapshot.session||''}})
        if(!response.ok)throw Error('マトリクスを取得できません。')
        const result=await response.json()
        if(evidenceJumpBlock(result,snapshot)||result.previewDigest!==expectedDigest||result.reviewDigest!==expectedReview)
          throw Error('候補の版が変わりました。閉じて開き直してください。')
        return result
      },{rowAxis,colAxis,outputId,signal:active.signal,start:matrixStart,total:data.total,stopSignal:stop.signal,
        onProgress:cursor=>{
          if(active.signal.aborted||!matrixRun.record(runId,cursor)||matrixData)return
          status.textContent='フィルタ範囲を集計中… · '+describeEvaluation(matrixRun.snapshot())
        }})
      if(active.signal.aborted||pageController.signal.aborted)return
      if(!result.stopped){matrixRun.record(runId,result.scanned);matrixRun.finish(runId)}
      matrixStopButton.disabled=true
      matrixData=result;renderRows(data,offset)
      matrixPrev.disabled=!matrixHistory.length;matrixNext.disabled=result.complete||result.scanned===result.start
    }catch(error){if(!active.signal.aborted&&!pageController.signal.aborted)status.textContent=error.message}
  }
  function moveMatrix(start){
    if(!lastData||!controller||controller.signal.aborted)return
    matrixStart=start;matrixData=null;rowOffset=colOffset=0;renderRows(lastData,offset);loadMatrix(lastData,controller)
  }
  matrixPrev.onclick=()=>{if(matrixHistory.length)moveMatrix(matrixHistory.pop())}
  matrixNext.onclick=()=>{
    if(matrixData&&!matrixData.complete){matrixHistory.push(matrixStart);moveMatrix(matrixData.scanned)}
  }
  gapsOnly.onchange=()=>page(0n)
  matrixToggle.onchange=()=>{retainedCell=null;page(0n)}
  matrixRow.onchange=()=>{
    if(matrixRow.value===matrixCol.value)matrixCol.value=[...matrixCol.options].find(o=>o.value!==matrixRow.value)?.value||''
    page(0n)
  }
  matrixCol.onchange=()=>{
    if(matrixRow.value===matrixCol.value)matrixRow.value=[...matrixRow.options].find(o=>o.value!==matrixCol.value)?.value||''
    page(0n)
  }
  transpose.onclick=()=>{
    if(!matrixData||!matrixToggle.checked)return
    const row=matrixRow.value,col=matrixCol.value
    matrixRow.value=col;matrixCol.value=row
    matrixData=transposeDecisionMatrix(matrixData)
    ;[rowOffset,colOffset]=[colOffset,rowOffset]
    if(matrixSelection){
      const [r,c]=JSON.parse(matrixSelection)
      matrixRestore=matrixSelection=JSON.stringify([c,r])
    }
    renderRows(lastData,offset)
  }
  matrixOutput.onchange=()=>page(0n)
  exportCsv.onclick=async()=>{
    if(draftView.checked&&!draftRevision){status.textContent='保存候補の読み込み後に出力してください。';return}
    exportController?.abort()
    const active=exportController=new AbortController()
    exportCsv.disabled=true;cancelCsv.hidden=false
    const exportFilters=new Map(filters), exportGaps=gapsOnly.checked, exportSearch=search
    const exportDraft=draftView.checked?draftRevision:null
    let exportDigest=digest, exportReviewDigest=reviewDigest
    try{
      const fetchPage=async(cursor,batch,gaps)=>{
        const query=new URLSearchParams({snapshot:snapshot.snapshotId,start:String(cursor),size:String(batch)})
        bindTable(query)
        if(exportDraft)query.set('draft',String(exportDraft))
        if(exportFilters.size)query.set('filter',JSON.stringify(Object.fromEntries(exportFilters)))
        if(gaps)query.set('gaps','1')
        if(exportSearch)query.set('q',exportSearch)
        const response=await requestDecisionPage(query,{
          signal:active.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
        if(!response.ok)throw Error('CSV 出力用の候補を取得できません。')
        const data=await response.json()
        if(evidenceJumpBlock(data,snapshot)||exportDigest&&exportDigest!==data.previewDigest||
          exportReviewDigest&&exportReviewDigest!==data.reviewDigest)
          throw Error('候補の版が変わりました。閉じて開き直してください。')
        exportDigest=data.previewDigest;exportReviewDigest=data.reviewDigest
        return data
      }
      if(typeof window.showSaveFilePicker==='function'){
        const handle=await window.showSaveFilePicker({suggestedName:'decision-preview.csv',
          types:[{description:'CSV',accept:{'text/csv':['.csv']}}]})
        if(active.signal.aborted)return
        const result=await writeDecisionExport(await handle.createWritable(),fetchPage,exportGaps,active.signal,
          ({scanned,total,count})=>{status.textContent='CSV 出力中 · '+scanned+' / '+total+' 行、出力 '+count+' 行'})
        status.textContent='CSV を出力しました（走査 '+result.scanned+' / '+result.total+' 行、出力 '+result.count+' 行）。'
        return
      }
      const chunks=[], encoder=new TextEncoder()
      let bytes=0,progress={scanned:0n,total:null,count:0n},partial=false
      try{
        await streamDecisionExport(fetchPage,chunk=>{
          const encoded=encoder.encode(chunk)
          if(bytes+encoded.byteLength>CSV_FALLBACK_BYTES){
            const error=Error('CSV のブラウザ内保存上限に達しました。');error.csvLimit=true;throw error
          }
          chunks.push(encoded);bytes+=encoded.byteLength
        },exportGaps,active.signal,value=>{progress=value})
      }catch(error){
        if(!error.csvLimit)throw error
        partial=true
      }
      if(active.signal.aborted)return
      if(partial&&!chunks.length){status.textContent='CSV の先頭ページがブラウザ内保存上限を超えたため出力できません。';return}
      const {scanned,total,count}=progress
      const blob=new Blob(chunks,{type:'text/csv;charset=utf-8'})
      const url=URL.createObjectURL(blob)
      const link=document.createElement('a')
      link.href=url;link.download=partial?'decision-preview-partial-0-'+scanned+'.csv':'decision-preview.csv'
      document.body.append(link);link.click();link.remove()
      setTimeout(()=>URL.revokeObjectURL(url),0)
      status.textContent=partial?
        'CSV を部分出力しました（走査 1–'+scanned+' / '+total+' 行、出力 '+count+' 行、未評価 '+(scanned+1n)+'–'+total+' 行）。':
        'CSV を出力しました（走査 '+scanned+' / '+total+' 行、出力 '+count+' 行）。'
    }catch(error){
      if(error.progress&&cancelled===active||!active.signal.aborted&&error.name!=='AbortError')status.textContent=error.message
    }
    finally{if(exportController===active){exportCsv.disabled=false;cancelCsv.hidden=true}}
  }
  cancelCsv.onclick=()=>{cancelled=exportController;exportController?.abort()}
  draftView.onchange=async()=>{
    const signal=draftLookup.begin()
    controller?.abort();matrixController?.abort();matrixStop?.abort()
    draftRevision=null
    if(draftView.checked){
      status.textContent='保存候補を取得中…'
      try{
        const query=new URLSearchParams({snapshot:snapshot.snapshotId})
        if(canonicalTable)query.set('table',canonicalTable)
        const response=await request((canonicalTable?'/api/v1/decision-record-draft?':'/api/v1/decision-draft?')+query,{
          signal,headers:{'X-SAEL-Session':snapshot.session||''}})
        if(!response.ok)throw Error('保存候補を取得できません。')
        const ctx=await response.json()
        if(!draftLookup.isCurrent(signal)||!draftView.checked)return
        if(!ctx.revision||ctx.stale)throw Error('現行版の保存候補がありません。')
        draftRevision=ctx.revision
      }catch(error){
        if(!draftLookup.isCurrent(signal))return
        draftView.checked=false;digest=null;reviewDigest=null;await page(0n)
        if(draftLookup.isCurrent(signal))status.textContent=error.message
        return
      }
    }
    digest=null;reviewDigest=null;history.length=0;filters.clear();filterLabels();page(0n)
  }
  button.onclick=()=>{
    if(takeCombinationResume(button)){
      const restore=resumeMatrix;resumeMatrix=null
      dialog.showModal();page(offset,restore);return
    }
    resumeMatrix=null
    canonicalTable=null;tableCursor=null;tablesStarted=false;tableLoad++;tablePicker.hidden=true;tableSelect.replaceChildren()
    digest=null;reviewDigest=null;retainedCell=null;draftView.checked=false;draftRevision=null;filters.clear();gapsOnly.checked=false;search='';searchInput.value='';filterLabels();dialog.showModal();page(0n)
  }
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  dialog.addEventListener('cancel',event=>{
    if(detail.childNodes.length||selected.size){
      event.preventDefault()
      detail.replaceChildren()
      selected.clear();pivot=null;retainedCell=null
      for(const cell of body.querySelectorAll('td'))cell.setAttribute('aria-selected','false')
    }
  })
  dialog.addEventListener('close',()=>{resetScan();draftLookup.cancel();controller?.abort();matrixController?.abort();exportController?.abort();exportCsv.disabled=false})
  prev.onclick=()=>{if(history.length)page(history.pop())}
  next.onclick=()=>{if(following!==null){history.push(offset);page(BigInt(following))}}
}
