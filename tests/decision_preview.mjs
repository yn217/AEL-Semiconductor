import assert from 'node:assert/strict'
import {buildDecisionCsv,buildTwoAxisMatrix,formatDecisionCsvCell,rowHasGap,collectDecisionExport,collectDecisionMatrix,streamDecisionExport,writeDecisionExport,interruptionMessage} from '../viewer/features/decision-table/decision-preview.mjs'

assert.match(interruptionMessage(9007199254740993n,9007199254740993n,2n),/未評価: 0 行/)
assert.throws(()=>interruptionMessage(9007199254740994n,9007199254740993n,2n),RangeError)
import {displayCaseId,evidenceJumpBlock,valueLabel} from '../viewer/features/decision-table/decision-preview.mjs'
import {rulePriorityLabel} from '../viewer/features/decision-table/decision-preview.mjs'
assert.equal(rulePriorityLabel({priority:null}),'優先順位なし')
assert.equal(rulePriorityLabel({priority:0,priorityAnchorRefs:[]}),'優先順位 0 · 根拠未確認')
assert.equal(rulePriorityLabel({priority:2,priorityAnchorRefs:['ANC-1']}),'優先順位 2')
{
  const {decisionRowDisplay,gapLabel}=await import('../viewer/features/decision-table/decision-preview.mjs')
  const mk=(state,gapKind)=>({outputId:'o',specificationState:state,gapKind,expectationCandidates:[]})
  const row={id:'R1',selections:{a:'0'},cells:[mk('undefined','spec_missing'),mk('needs_review','evidence_unconfirmed'),mk('conflict','conflict'),mk('defined',null)]}
  const shownCells=decisionRowDisplay(row,['a']).cells
  assert.deepEqual(shownCells.map(c=>c.gapLabel),['仕様欠落','根拠未確認','競合',null])
  assert.equal(new Set(shownCells.slice(0,3).map(c=>c.text)).size,3)
  assert.doesNotMatch(shownCells[3].text,/仕様欠落|根拠未確認|競合/)
  assert.equal(gapLabel({}),null)
  const {rowStateText}=await import('../viewer/features/decision-table/decision-preview.mjs')
  const plain={applicability:'unknown',reachability:'unknown',stimulusLegality:'unknown',cells:[mk('defined',null)]}
  assert.equal(rowStateText(plain),'記述あり')
  assert.equal(rowStateText({...plain,reachability:'unreachable'}),'到達不能 · 記述あり')
  assert.equal(rowStateText({...plain,stimulusLegality:'forbidden'}),'禁止 · 記述あり')
  assert.equal(rowStateText({...plain,applicability:'excluded',reachability:'unreachable',stimulusLegality:'forbidden'}),'承認済み対象外 · 到達不能 · 禁止 · 記述あり')
  assert.equal(rowStateText({...plain,reachability:'reachable',stimulusLegality:'allowed'}),'記述あり')
}
const shown={snapshotId:'S1',profileId:'default',projectId:'P'}
assert.equal(evidenceJumpBlock({...shown},shown),'')
assert.match(evidenceJumpBlock({...shown,snapshotId:'S0'},shown),/S0.*S1/)
assert.match(evidenceJumpBlock({...shown,profileId:'other'},shown),/other/)
assert.match(evidenceJumpBlock({...shown,profileId:undefined},shown),/profile/)
assert.match(evidenceJumpBlock({...shown,projectId:'other'},shown),/プロジェクト/)
assert.ok(evidenceJumpBlock(null,shown))
{
  const {evidenceLinkState,relatedReviewLabel,relatedLinkLabel}=await import('../viewer/features/decision-table/decision-preview.mjs')
  const anchor={artifact:'spec',span:{start:1,end:2}}
  const ok=evidenceLinkState('A1',anchor,'')
  assert.equal(ok.disabled,false);assert.match(ok.text,/原文へ/)
  const none=evidenceLinkState('A2',undefined,'')
  assert.equal(none.disabled,true);assert.match(none.text,/根拠未解決/);assert.doesNotMatch(none.text,/原文へ/)
  assert.equal(evidenceLinkState('A1',anchor,'版が異なります').disabled,true)
  assert.equal(evidenceLinkState('A2',undefined,'x').disabled,true)
  assert.equal(relatedReviewLabel('proposed'),'候補')
  assert.equal(relatedReviewLabel('approved'),'承認済み')
  assert.notEqual(relatedReviewLabel('proposed'),relatedReviewLabel('approved'))
  assert.equal(relatedLinkLabel({requirementId:'R',artifactKind:'sva',anchorId:'A',
    reviewState:'approved',patternId:'VP',patternReviewState:'proposed'}),
    'R · sva · A · 承認済み · パタン VP (候補)')
  assert.notEqual(relatedReviewLabel('proposed'),'承認済み')
  assert.equal(relatedReviewLabel('rejected'),'却下')
}
assert.equal(displayCaseId('DC-0123456789ABCDEF0123456789ABCDEF'), 'DC-01234567…CDEF')
assert.equal(displayCaseId('CASE-12'), 'CASE-12')
{
  const lit=(type,value)=>({kind:'literal',value:{type,value}})
  const labels=[lit('integer','0'),lit('bool',false),lit('bits','x'),lit('bits','z'),lit('text','0'),
    {kind:'hold'},{kind:'dont_care'},{kind:'undefined',reason:'no statement'},{kind:'unknown'}].map(valueLabel)
  assert.equal(new Set(labels).size,labels.length)
  assert.equal(valueLabel(lit('bool',false)),'bool: false')
  assert.equal(valueLabel({kind:'hold'}),'保持 [hold]')
  assert.equal(valueLabel({kind:'dont_care'}),'不問 [dont_care]')
  assert.equal(valueLabel({kind:'unknown'}),'未判定 [unknown]')
  assert.equal(valueLabel({kind:'undefined',reason:'no statement'}),'仕様未定義 [undefined] · no statement')
  assert.equal(valueLabel({kind:'literal',value:{type:'bits',value:'0xz'}}),'bits: 0xz')
  assert.equal(valueLabel({kind:'not_applicable'}),'対象外 [not_applicable]')
}

assert.equal(formatDecisionCsvCell('plain'),'plain')
assert.equal(formatDecisionCsvCell(null),'')
assert.equal(formatDecisionCsvCell('=1+1'),"'=1+1")
assert.equal(formatDecisionCsvCell('+cmd'),"'+cmd")
assert.equal(formatDecisionCsvCell('  =1+1'),"'  =1+1")
assert.equal(formatDecisionCsvCell('\uFEFF@cmd'),"'\uFEFF@cmd")
assert.equal(formatDecisionCsvCell('-1'),"'-1")
assert.equal(formatDecisionCsvCell('@SUM(A1)'),"'@SUM(A1)")
assert.equal(formatDecisionCsvCell('\tfoo'),"'\tfoo")
assert.equal(formatDecisionCsvCell('\rbar'),'"\'\rbar"')
assert.equal(formatDecisionCsvCell('a,b'),'"a,b"')
assert.equal(formatDecisionCsvCell('a"b'),'"a""b"')
assert.equal(formatDecisionCsvCell('=a,b'),'"\'=a,b"')

const definedRow={
  id:'DC-1',
  selections:{rst:'1',wr:'1'},
  cells:[
    {outputId:'wr_accept',specificationState:'defined',expectationCandidates:[{kind:'literal',value:{type:'integer',value:'1'}}]},
    {outputId:'rd_accept',specificationState:'defined',expectationCandidates:[{kind:'literal',value:{type:'integer',value:'0'}}]},
  ],
}
const gapRow={
  id:'DC-2',
  selections:{rst:'1',wr:'=bad'},
  cells:[
    {outputId:'wr_accept',specificationState:'needs_review',expectationCandidates:[{kind:'expression',text:'@ref, "quoted"'}]},
    {outputId:'rd_accept',specificationState:'unknown',expectationCandidates:[]},
  ],
}
assert.equal(rowHasGap(definedRow),false)
assert.equal(rowHasGap(gapRow),true)

const csv=buildDecisionCsv(['rst','wr'],['wr_accept','rd_accept'],[definedRow,gapRow])
assert.ok(csv.startsWith('\ufeff'))
const lines=csv.slice(1).trimEnd().split('\r\n')
assert.ok(lines[0].includes('wr_accept:sourceAnchors')&&lines[0].includes('rd_accept:evidence'))
{
  const row={id:'E',selections:{},cells:[{outputId:'out',specificationState:'defined',
    matchedRuleIds:['R'],expectationCandidates:[{kind:'hold',sourceAnchorRefs:['=unsafe','A']}],
    verificationState:'not_run',obligationRefs:['O'],traceRefs:['T'],evidenceRefs:[]}]}
  const output=buildDecisionCsv([],['out'],[row]).slice(1).split('\r\n')[1]
  assert.ok(output.endsWith(",R,'=unsafe / A,not_run,O,T,"))
}
assert.ok(lines[0].startsWith('caseId,rst,wr,rowState,wr_accept:state,wr_accept:gap,wr_accept:expectation,rd_accept:state,rd_accept:gap,rd_accept:expectation,hasGap,'))
assert.ok(lines[1].startsWith('DC-1,1,1,記述あり,defined,,integer: 1,defined,,integer: 0,false,'))
assert.ok(lines[2].startsWith('DC-2,1,\'=bad,要レビュー / 未判定,needs_review,,"\'@ref, ""quoted""",unknown,,,true,'))
{
  const excluded={...gapRow,id:'DC-3',applicability:'excluded',reachability:'unreachable',stimulusLegality:'forbidden'}
  const excludedLine=buildDecisionCsv(['rst','wr'],['wr_accept'],[excluded]).slice(1).trimEnd().split('\r\n')[1]
  assert.ok(excludedLine.startsWith('DC-3,1,\'=bad,承認済み対象外 · 到達不能 · 禁止 · 要レビュー / 未判定,needs_review,,"\'@ref, ""quoted""",false,'))
  const spec={id:'DC-4',selections:{rst:'1',wr:'=bad'},cells:[{outputId:'wr_accept',specificationState:'undefined',gapKind:'spec_missing',expectationCandidates:[]}]}
  const specLine=buildDecisionCsv(['rst','wr'],['wr_accept'],[spec]).slice(1).trimEnd().split('\r\n')[1]
  assert.ok(specLine.startsWith('DC-4,1,\'=bad,未定義,undefined,仕様欠落,,true,'))
}

const matrix=buildTwoAxisMatrix([definedRow,gapRow],'rst','wr','wr_accept')
assert.deepEqual(matrix.rowValues,['1'])
assert.deepEqual(matrix.colValues,['1','=bad'])
assert.equal(matrix.cells.get('1\x001').count,1)
assert.equal(matrix.cells.get('1\x001').gapCount,0)
assert.equal(matrix.cells.get('1\x00=bad').gapCount,1)
assert.deepEqual(matrix.cells.get('1\x00=bad').states,{needs_review:1})

{
  const {approvalImpactLines}=await import('../viewer/features/decision-table/decision-preview.mjs')
  const base={changedRulesCount:0,changedRules:[],domainOrOutputsChanged:true}
  const none=approvalImpactLines({...base,coverageChangedRulesCount:0,coverageChangedRules:[]})
  assert.equal(none.length,1)
  assert.deepEqual(approvalImpactLines(base),none)
  const lines=approvalImpactLines({...base,coverageChangedRulesCount:3,coverageChangedRules:['R1','R2']})
  assert.equal(lines.length,2)
  assert.match(lines[1],/3 件.*R1, R2 ….*再レビュー/)
  assert.doesNotMatch(lines[0],/R1/)
}

console.log('Decision preview: PASS')
const signal=new AbortController().signal
const chunks=[],streamCursors=[]
const streamed=await streamDecisionExport(async(cursor,size,gaps)=>{
  streamCursors.push(cursor)
  assert.equal(size,100n);assert.equal(gaps,true)
  return {axes:['rst','wr'],outputs:['wr_accept','rd_accept'],total:'1200',
    rows:cursor===0n?[definedRow]:cursor===1000n?[]:[gapRow],
    next:cursor===0n?'100':cursor===100n?'1000':null}
},async chunk=>{chunks.push(chunk)},true,signal)
assert.deepEqual(streamCursors,[0n,100n,1000n])
assert.equal(chunks.join(''),csv)
assert.deepEqual(streamed,{scanned:1200n,total:1200n,count:2n})
await assert.rejects(()=>streamDecisionExport(async()=>({
  axes:[],outputs:[],total:'5',rows:[],next:'0'
}),async()=>assert.fail('invalid page written'),true,signal))
let layoutWrites=0
await assert.rejects(()=>streamDecisionExport(async cursor=>({
  axes:cursor===0n?['rst']:['changed'],outputs:[],total:'2',rows:[],next:cursor===0n?'1':null
}),async()=>{layoutWrites++},true,signal),/列構成/)
assert.equal(layoutWrites,1)
await assert.rejects(()=>streamDecisionExport(async()=>({
  axes:[],outputs:[],total:'1',start:'1',rows:[],next:null
}),async()=>assert.fail('wrong offset written'),true,signal),/ページ内容/)
const streamCancel=new AbortController()
await assert.rejects(()=>streamDecisionExport(async()=>({
  axes:[],outputs:[],total:'2',rows:[],next:'1'
}),async()=>streamCancel.abort(),true,streamCancel.signal))
const cursors=[]
const sparse=await collectDecisionExport(async(cursor,size,gaps)=>{
  cursors.push(cursor);assert.equal(gaps,true);assert.ok(size<=100n)
  return {axes:['rst'],outputs:['wr'],total:'1500',rows:cursor===0n?[]:[gapRow],
    next:cursor===0n?'1000':null}
},true,signal)
assert.deepEqual(cursors,[0n,1000n])
assert.deepEqual(sparse.rows,[gapRow])
assert.equal(sparse.complete,true)
assert.equal(sparse.scanned,1500n)
const partial=await collectDecisionExport(async cursor=>({
  axes:[],outputs:[],total:'20000',rows:[],next:String(cursor+1000n)
}),true,signal)
assert.equal(partial.complete,false)
assert.equal(partial.scanned,10000n)
await assert.rejects(()=>collectDecisionExport(async()=>({
  axes:[],outputs:[],total:'5',rows:[],next:'0'
}),true,signal))
const canceled=new AbortController();canceled.abort()
await assert.rejects(()=>collectDecisionExport(()=>{throw Error('unexpected fetch')},true,canceled.signal))
const aggregate=await collectDecisionMatrix(async cursor=>({
  total:'3',rows:cursor===0n?[definedRow]:[gapRow,{...definedRow,id:'DC-3'}],
  next:cursor===0n?'1':null,anchors:{source:'page-'+cursor}
}),{rowAxis:'rst',colAxis:'wr',outputId:'wr_accept',signal})
assert.deepEqual(aggregate.colValues,['1','=bad'])
assert.equal(aggregate.cells.get('1\x001').count,2)
assert.equal(aggregate.cells.get('1\x00=bad').gapCount,1)
assert.equal(aggregate.cells.get('1\x00=bad').anchors.source,'page-1')
assert.equal(aggregate.complete,true)
const bounded=await collectDecisionMatrix(async cursor=>({
  total:'20000',rows:[],next:String(cursor+1000n)
}),{rowAxis:'rst',colAxis:'wr',outputId:'wr_accept',signal})
assert.equal(bounded.complete,false)
assert.equal(bounded.scanned,10000n)
const resumed=await collectDecisionMatrix(async cursor=>({
  total:'20000',rows:[],next:cursor+1000n===20000n?null:String(cursor+1000n)
}),{rowAxis:'rst',colAxis:'wr',outputId:'wr_accept',signal,start:10000n})
assert.equal(resumed.start,10000n)
assert.equal(resumed.scanned,20000n)
assert.equal(resumed.complete,true)
await assert.rejects(()=>collectDecisionMatrix(async()=>({total:'2',rows:[],next:'0'}),
  {rowAxis:'rst',colAxis:'wr',outputId:'wr_accept',signal}))

// DT-AT-07: partial evaluation, stop, and stale responses
{
  const {createEvaluationRun,describeEvaluation}=await import('../viewer/features/decision-table/decision-coverage.mjs')
  const run=createEvaluationRun()
  const id=run.begin(5000n)
  assert.equal(describeEvaluation(run.snapshot()),'対象 5000 件 · 評価済み なし · 未評価 1–5000 · 評価中')
  assert.equal(run.record(id,1000n),true)
  assert.equal(describeEvaluation(run.snapshot()),'対象 5000 件 · 評価済み 1–1000 · 未評価 1001–5000 · 評価中')
  assert.equal(run.stop(id),true)
  assert.equal(run.record(id,2000n),false)
  const stopped=run.snapshot()
  assert.equal(stopped.status,'stopped')
  assert.equal(stopped.evaluatedEnd,1000n)
  assert.equal(stopped.unevaluated,4000n)
  assert.match(describeEvaluation(stopped),/中断.*PASS・仕様欠落ではありません/)
  const id2=run.begin(300n)
  assert.equal(run.record(id,3000n),false)
  assert.equal(run.stop(id),false)
  assert.equal(run.snapshot().status,'running')
  assert.equal(run.record(id2,300n),true)
  assert.equal(run.snapshot().status,'complete')
  assert.equal(run.record(id2,200n),false)
  const range=run.begin(5000n,2000n)
  assert.equal(describeEvaluation(run.snapshot()),'対象 5000 件 · 評価済み なし · 未評価 1–2000、2001–5000 · 評価中')
  assert.equal(run.record(range,3000n),true)
  assert.equal(describeEvaluation(run.snapshot()),'対象 5000 件 · 評価済み 2001–3000 · 未評価 1–2000、3001–5000 · 評価中')
  assert.equal(run.record(range,5000n),true)
  assert.match(describeEvaluation(run.snapshot()),/未評価 1–2000 · 範囲の評価完了/)
  assert.throws(()=>run.begin(10n,11n),RangeError)
  const capped=createEvaluationRun()
  const capId=capped.begin(20000n)
  assert.equal(capped.record(capId,10000n),true)
  assert.equal(capped.finish(capId),true)
  assert.equal(capped.snapshot().status,'capped')
  assert.equal(describeEvaluation(capped.snapshot()),'対象 20000 件 · 評価済み 1–10000 · 未評価 10001–20000 · 上限到達で部分評価（残りは未評価。PASS・仕様欠落ではありません）')
  assert.equal(capped.record(capId,20000n),false)
  assert.equal(capped.finish(capId),false)
  const staleCap=capped.begin(5n)
  assert.equal(capped.finish(capId),false)
  assert.equal(capped.snapshot().status,'running')
  assert.equal(capped.finish(staleCap),true)
  const done=createEvaluationRun()
  const doneId=done.begin(3n)
  assert.equal(done.record(doneId,3n),true)
  assert.equal(done.finish(doneId),false)
  assert.equal(done.snapshot().status,'complete')

  const stop=new AbortController(),abort=new AbortController()
  const seen=[]
  let release
  const slow=new Promise(resolve=>{release=resolve})
  const mkRow=n=>({id:'R'+n,selections:{rst:'0',wr:String(n)},cells:[{outputId:'o',specificationState:'defined'}]})
  const result=collectDecisionMatrix(async cursor=>{
    const c=Number(cursor)
    if(c===2000)await slow
    return {total:'5000',rows:[mkRow(c)],next:String(c+1000)}
  },{rowAxis:'rst',colAxis:'wr',outputId:'o',signal:abort.signal,stopSignal:stop.signal,
    onProgress:cursor=>seen.push(cursor)})
  await new Promise(r=>setTimeout(r,10))
  stop.abort()
  release()
  const partial=await result
  assert.equal(partial.stopped,true)
  assert.equal(partial.complete,false)
  assert.equal(partial.scanned,2000n)
  assert.deepEqual(seen,[1000n,2000n])
  assert.equal(partial.cells.size,2)
  assert.equal(partial.total,5000n)
}
{
  // A stop returns at once with already aggregated rows even if the next page never answers.
  const stop=new AbortController(),abort=new AbortController()
  const mkRow=n=>({id:'R'+n,selections:{rst:'0',wr:String(n)},cells:[{outputId:'o',specificationState:'defined'}]})
  const result=collectDecisionMatrix(cursor=>cursor===0n?
    Promise.resolve({total:'5000',rows:[mkRow(0)],next:'1000'}):new Promise(()=>{}),
  {rowAxis:'rst',colAxis:'wr',outputId:'o',signal:abort.signal,stopSignal:stop.signal})
  await new Promise(r=>setTimeout(r,10))
  stop.abort()
  const partial=await result
  assert.equal(partial.stopped,true)
  assert.equal(partial.complete,false)
  assert.equal(partial.scanned,1000n)
  assert.equal(partial.cells.size,1)
  // A rejected late page after the stop is swallowed.
  const stop2=new AbortController()
  const late=collectDecisionMatrix(()=>new Promise((_,reject)=>setTimeout(()=>reject(Error('late')),20)),
    {rowAxis:'rst',colAxis:'wr',outputId:'o',signal:abort.signal,stopSignal:stop2.signal,total:5000n})
  stop2.abort()
  const stoppedBeforeFirst=await late
  assert.equal(stoppedBeforeFirst.stopped,true)
  assert.equal(stoppedBeforeFirst.total,5000n)
  assert.equal(stoppedBeforeFirst.scanned,0n)
  // Transport cancellation must still return the accumulated partial result.
  const transportStop=new AbortController()
  const cancelled=collectDecisionMatrix(cursor=>cursor===0n?
    Promise.resolve({total:'5000',rows:[mkRow(0)],next:'1000'}):
    new Promise((_,reject)=>transportStop.signal.addEventListener('abort',()=>
      reject(new DOMException('Aborted','AbortError')),{once:true})),
    {rowAxis:'rst',colAxis:'wr',outputId:'o',signal:abort.signal,stopSignal:transportStop.signal})
  await new Promise(resolve=>setTimeout(resolve,0))
  transportStop.abort()
  const cancelledResult=await cancelled
  assert.equal(cancelledResult.stopped,true)
  assert.equal(cancelledResult.scanned,1000n)
  assert.equal(cancelledResult.cells.size,1)
  await new Promise(r=>setTimeout(r,40))
}
{
  const ac=new AbortController()
  const written=[]
  let err
  try{
    await streamDecisionExport(async cursor=>{
      if(cursor===100n)ac.abort()
      return {total:'350',axes:['rst'],outputs:[],rows:[],next:String(cursor+100n)}
    },c=>written.push(c),false,ac.signal)
  }catch(e){err=e}
  assert.equal(err.name,'AbortError')
  assert.equal(err.progress.scanned,100n)
  assert.equal(err.progress.total,350n)
  assert.match(err.message,/未評価: 101–350 行（250 行）。出力は破棄しました。/)
  assert.match(interruptionMessage(0n,null,0n),/全範囲/)
  const ac2=new AbortController();ac2.abort()
  await assert.rejects(()=>collectDecisionExport(async()=>({}),false,ac2.signal),e=>e.progress.total===null)
}

{
  const events=[]
  const writable={write:async chunk=>events.push('write'),close:async()=>events.push('close'),abort:async()=>events.push('abort')}
  const result=await writeDecisionExport(writable,async()=>({total:'1',axes:['rst'],outputs:[],rows:[definedRow],next:null}),
    true,signal)
  assert.deepEqual(events,['write','close'])
  assert.deepEqual(result,{scanned:1n,total:1n,count:1n})
}
{
  const events=[]
  const writable={write:async()=>events.push('write'),close:async()=>events.push('close'),abort:async()=>events.push('abort')}
  await assert.rejects(()=>writeDecisionExport(writable,async cursor=>{
    if(cursor===100n)throw Error('network down')
    return {total:'350',axes:['rst'],outputs:[],rows:[definedRow],next:'100'}
  },true,signal),/network down/)
  assert.deepEqual(events,['write','abort'])
}

// D07 (#158, DT-AT-02 / DT-D03): missing, unconfirmed and conflict stay separate in matrix and CSV.
{
  const mk=(id,wr,state)=>({id,selections:{rst:'1',wr},cells:[{outputId:'o',specificationState:state,expectationCandidates:[]}]})
  const rows=[mk('M','0','undefined'),mk('U','1','unknown'),mk('C','2','conflict'),mk('D','3','defined')]
  const m=buildTwoAxisMatrix(rows,'rst','wr','o')
  assert.deepEqual(m.cells.get('1\x000').states,{undefined:1})
  assert.deepEqual(m.cells.get('1\x001').states,{unknown:1})
  assert.deepEqual(m.cells.get('1\x002').states,{conflict:1})
  assert.equal(m.cells.get('1\x003').gapCount,0)
  const out=buildDecisionCsv(['rst','wr'],['o'],rows).slice(1).trimEnd().split('\r\n')
  assert.deepEqual(out.slice(1).map(l=>l.split(',')[4]),['undefined','unknown','conflict','defined'])
}
