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

function describe(row,onLocate){
  const item=document.createElement('details')
  item.append(node('summary',[row.kind,row.name,row.scope,'L'+row.span.startLine].filter(Boolean).join(' · ')))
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
  if(!row.assertionResults?.length)item.append(node('p','対応する実行統計なし · 実行結果未確認'))
  for(const result of row.assertionResults||[]){
    item.append(node('strong',['実行証跡候補',result.runId,result.instanceRef,result.status].filter(Boolean).join(' · ')))
    if(result.reason)item.append(node('p',result.reason))
    if(result.counts)item.append(node('p',Object.entries(counts).map(([key,label])=>{
      const n=result.counts[key]
      return label+' '+(Number.isSafeInteger(n)&&n>=0?n:'不明')
    }).join(' · ')))
  }
  return item
}

export async function inspectComparisonSva(host,anchor,snapshot,signal,request=fetch,onLocate=null){
  let ticket=0
  const current=id=>id===ticket&&!signal.aborted&&host.isConnected
  async function show(offset){
    const id=++ticket
    host.replaceChildren(node('p','SVA 構文を取得中…'))
    try{
      const query=new URLSearchParams({anchor:anchor.id,offset:String(offset)})
      const result=await pollAnalysis(async requestSignal=>{
        const response=await request('/api/v1/sva/'+snapshot.snapshotId+'/'+anchor.artifact+'?'+query,
          {signal:requestSignal,headers:{'X-SAEL-Session':snapshot.session||''}})
        if(!response.ok)throw Error('SVA 構文を取得できません。')
        return response.json()
      },{signal,isCurrent:()=>current(id)})
      if(!current(id)||!result)return
      if(result.state!=='ready'||result.stale)throw Error(result.stale?'原文が失効しています。':'SVA 解析が完了していません。')
      host.replaceChildren(node('small','静的な構文候補 · 意味一致と実行成功は未判定'))
      if(result.conditional||result.parseDiagnostics)host.append(node('p','条件付き構文または構文診断あり'))
      if(result.attemptImportError)host.append(node('p','実行統計の読み込みに失敗しました。'))
      if(!result.items.length)host.append(node('p','この範囲に構文候補はありません。'))
      for(const row of result.items)host.append(describe(row,onLocate))
      if(result.items.length===1)host.querySelector('details').open=true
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
