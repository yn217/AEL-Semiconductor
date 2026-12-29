import {uvmAspectEvidence} from './verification-aspect-evidence.mjs'
import {pollAnalysis} from '../../components/analysis-poll.mjs'
import {expectedTiming} from '../waveform/sva-assertion.mjs'

const labels={expression:'式',clock:'クロック',disable:'無効化条件',antecedent:'前件',implication:'含意',consequent:'後件'}
const counts={attemptCount:'試行',nonvacuousPassCount:'非空成功',vacuousCount:'空成功',
  failCount:'失敗',disabledCount:'無効',pendingCount:'未完'}

function node(tag,text){
  const el=document.createElement(tag)
  el.textContent=text
  return el
}

const states={
  failed:'失敗あり',attempt0:'試行ゼロ',pending:'未完あり',disabled:'全試行無効',
  vacuous_only:'空成功のみ',nonvacuous_pass:'非空成功あり',not_run:'未実行',
  constraint_violated:'制約違反あり',constraint_checked:'制約確認済み',
  covered:'カバー成立',not_covered:'カバー未成立',unknown:'未判定',
  supported:'根拠あり',partial:'一部のみ',unmet_needs:'必要条件未充足',
  match:'構文一致',mismatch:'構文不一致',satisfied:'充足',unsatisfied:'未充足'
}
const fieldNames={...labels,kind:'種別',operator:'含意',disable_iff:'無効化条件',sample_phase:'サンプル位相'}
const stateLabel=value=>Object.hasOwn(states,value)?states[value]:value||'未判定'

function syntaxComparison(result,parts,location){
  const table=document.createElement('table')
  table.className='sva-syntax-checks'
  table.append(node('caption',['仕様との構文照合',result.checkpointRef,result.instanceRef,stateLabel(result.status)]
    .filter(Boolean).join(' · ')))
  const header=document.createElement('tr')
  for(const label of ['項目','仕様','SVA 原文','照合'])header.append(node('th',label))
  table.append(header)
  for(const check of result.checks||[]){
    const tr=document.createElement('tr'),field=node('th','')
    tr.dataset.check=check.status
    const key=check.field==='disable_iff'?'disable':check.field
    field.append(location(fieldNames[check.field]||check.field,parts[key]?.span))
    // Null may mean an explicitly absent operator, or insufficient syntax.
    const absent=check.status==='unknown'?'未指定／不明':'なし'
    tr.append(field,node('td',check.expected??absent),node('td',check.observed??absent),
      node('td',stateLabel(check.status)))
    table.append(tr)
  }
  return table
}

function checkpointEvidence(result){
  const section=node('section','')
  section.append(node('strong','観測点 '+result.checkpointId+' · '+stateLabel(result.status)))
  if(result.reason)section.append(node('p','判定理由 · '+result.reason))
  const needs={antecedent:'前件成立',observation:'観測',completion:'完了'}
  section.append(node('p',Object.entries(needs).map(([key,label])=>label+' '+
    (result.missing?.includes(key)?'要件未定義':stateLabel(result.needChecks?.[key]))).join(' · ')))
  if(result.remainingObligations?.length)section.append(node('p','残りの検証義務 · '+result.remainingObligations.join('、')))
  return section
}

function describe(row,onLocate){
  const item=document.createElement('details')
  const outcomes=new Set()
  for(const result of row.assertionResults||[]){
    outcomes.add(stateLabel(result.status))
    for(const condition of result.conditions||[])outcomes.add(stateLabel(condition))
  }
  if(row.semanticComparisons?.some(c=>c.status==='mismatch'))outcomes.add('構文不一致')
  item.append(node('summary',[row.kind,row.name,row.scope,'L'+row.span.startLine,...outcomes].filter(Boolean).join(' · ')))
  function location(label,span){
    const canJump=onLocate&&span&&[span.startLine,span.endLine,span.startColumn,span.endColumn]
      .every(n=>Number.isSafeInteger(n)&&n>0)&&span.endLine>=span.startLine
    const text=span?label+' · L'+span.startLine+':'+span.startColumn:label
    if(!canJump)return node('span',text)
    const button=node('button',text)
    button.type='button'
    button.onclick=()=>onLocate(span,label)
    return button
  }
  item.append(location('構文全体',row.span))
  function component(label,part){
    const line=document.createElement('p')
    line.append(location(label,part.span),' ',node('code',String(part.text??part)+(part.truncated?' …':'')))
    item.append(line)
  }
  function components(parts,prefix=''){
    for(const [key,label] of Object.entries(labels)){
      if(parts[key])component(prefix+label,parts[key])
    }
    for(const part of parts.temporal||[])component(prefix+part.kind,part)
  }
  components(row.components||{})
  if(row.components?.implication){
    const timing=expectedTiming(row)
    item.append(node('p',timing.status==='derived'?'構文上の後件開始 · '+timing.label:'後件開始未判定 · '+timing.reason))
  }
  if(row.reference?.span){
    item.append(location('宣言候補 '+row.reference.name,row.reference.span))
    if(row.referencedProperty?.components){
      item.append(node('small','同一スコープの宣言 · 呼び出し側との条件統合は未確認'))
      components(row.referencedProperty.components,'宣言側 ')
    }
  }else if(row.reference)item.append(node('p','参照先未解決 · '+row.reference.name))
  for(const comparison of row.semanticComparisons||[]){
    item.append(syntaxComparison(comparison,row.components||{},location))
    if(comparison.sourceAnchorRefs?.length)item.append(node('small','仕様根拠 · '+comparison.sourceAnchorRefs.join('、')))
  }
  if(!row.assertionResults?.length)item.append(node('p','対応する実行統計なし · 実行結果未確認'))
  for(const result of row.assertionResults||[]){
    item.append(node('strong',['実行証跡候補',result.runId,result.instanceRef,stateLabel(result.status)].filter(Boolean).join(' · ')))
    if(result.conditions?.length)item.append(node('p','併存する条件 · '+result.conditions.map(stateLabel).join('、')))
    if(result.toolSemanticsRef)item.append(node('small','集計規則 · '+result.toolSemanticsRef))
    if(result.reason)item.append(node('p',result.reason))
    if(result.counts)item.append(node('p',Object.entries(counts).map(([key,label])=>{
      const n=result.counts[key]
      return label+' '+(Number.isSafeInteger(n)&&n>=0?n:'不明')
    }).join(' · ')))
  }
  for(const checkpoint of row.checkpointResults||[])item.append(checkpointEvidence(checkpoint))
  return item
}

function describeUvm(rows,host,onLocate){
  const aspects={stimulus:'刺激',constraint:'制約',ordering:'順序',handshake:'受け渡し',
    observation:'観測',sample_phase:'サンプル時点',oracle:'期待値・比較',configuration:'構成',termination:'終了条件'}
  const bySpan=new Map()
  for(const [aspect,label] of Object.entries(aspects)){
    for(const lead of uvmAspectEvidence(rows,aspect)){
      if(!bySpan.has(lead.span))bySpan.set(lead.span,{labels:[],note:lead.note})
      bySpan.get(lead.span).labels.push(label)
    }
  }
  host.append(node('p','静的な記述のみ · 実際の起動、制約の充足、DUT への駆動、接続先は未確認'))
  for(const row of rows){
    const lead=bySpan.get(row.span)
    const label=lead?.labels.join('・')||row.role||row.category||row.kind
    const line=node('div','')
    const jump=node('button',label+' · L'+row.span.startLine+' · '+(row.name||row.kind))
    jump.type='button'
    jump.onclick=()=>onLocate(row.span,label)
    line.append(jump)
    const detail=[row.scope,row.role,row.base,row.callArguments||row.arguments].filter(Boolean)
    if(detail.length)line.append(node('code',detail.join(' · ')))
    if(lead)line.append(node('small',lead.note))
    host.append(line)
  }
}

export function inspectComparisonSva(host,anchor,snapshot,signal,request=fetch,onLocate=null){
  return inspectSyntax('sva',host,anchor,snapshot,signal,request,onLocate)
}

export function inspectComparisonUvm(host,anchor,snapshot,signal,onLocate,request=fetch){
  return inspectSyntax('uvm',host,anchor,snapshot,signal,request,onLocate)
}

async function inspectSyntax(kind,host,anchor,snapshot,signal,request,onLocate){
  const name=kind.toUpperCase()
  let ticket=0
  const current=id=>id===ticket&&!signal.aborted&&host.isConnected
  async function show(offset){
    const id=++ticket
    host.replaceChildren(node('p',name+' 構文を取得中…'))
    try{
      const query=new URLSearchParams({anchor:anchor.id,offset:String(offset)})
      const result=await pollAnalysis(async requestSignal=>{
        const response=await request('/api/v1/'+kind+'/'+snapshot.snapshotId+'/'+anchor.artifact+'?'+query,
          {signal:requestSignal,headers:{'X-SAEL-Session':snapshot.session||''}})
        if(!response.ok)throw Error(name+' 構文を取得できません。')
        return response.json()
      },{signal,isCurrent:()=>current(id)})
      if(!current(id)||!result)return
      if(result.state!=='ready'||result.stale)throw Error(result.stale?'原文が失効しています。':name+' 解析が完了していません。')
      host.replaceChildren(node('small','静的な構文候補 · 意味一致と実行成功は未判定'))
      if(result.conditional||result.parseDiagnostics)host.append(node('p','条件付き構文または構文診断あり'))
      if(result.attemptImportError)host.append(node('p','実行統計の読み込みに失敗しました。'))
      if(!result.items.length)host.append(node('p','この範囲に構文候補はありません。'))
      else{
        host.append(node('small',' · '+(offset+1)+'–'+(offset+result.items.length)+' / '+result.total))
        if(kind==='uvm')describeUvm(result.items,host,onLocate)
        else{
          for(const row of result.items)host.append(describe(row,onLocate))
          if(result.items.length===1)host.querySelector('details').open=true
        }
      }
      for(const [label,start] of [['前の構文候補',result.previousOffset],['次の構文候補',result.nextOffset]]){
        if(start==null)continue
        const button=node('button',label)
        button.onclick=()=>show(start)
        host.append(button)
      }
    }catch(error){
      if(!current(id))return
      const retry=node('button','再取得')
      retry.onclick=()=>show(offset)
      host.replaceChildren(node('p',error.message),retry)
    }
  }
  await show(0)
}
