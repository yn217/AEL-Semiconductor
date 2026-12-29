import {pollAnalysis} from '../../components/analysis-poll.mjs'
import {expectedTiming} from '../waveform/sva-assertion.mjs'

const labels={clock:'クロック',disable:'無効化条件',antecedent:'前件',implication:'含意',consequent:'後件'}
const counts={attemptCount:'試行',nonvacuousPassCount:'非空成功',vacuousCount:'空成功',
  failCount:'失敗',disabledCount:'無効',pendingCount:'未完'}

function node(tag,text){
  const el=document.createElement(tag)
  el.textContent=text
  return el
}

function describe(row){
  const item=document.createElement('details')
  item.append(node('summary',[row.kind,row.name,row.scope,'L'+row.span.startLine].filter(Boolean).join(' · ')))
  const parts=row.components||{}
  for(const [key,label] of Object.entries(labels)){
    const part=parts[key]
    if(!part)continue
    const location=part.span?' L'+part.span.startLine:''
    item.append(node('p',label+location+' · '+(part.text??part)+(part.truncated?' …':'')))
  }
  for(const part of parts.temporal||[])item.append(node('p',part.kind+' · '+part.text))
  if(parts.implication){
    const timing=expectedTiming(row)
    item.append(node('p',timing.status==='derived'?'構文上の後件開始 · '+timing.label:'後件開始未判定 · '+timing.reason))
  }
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

export async function inspectComparisonSva(host,anchor,snapshot,signal,request=fetch){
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
      for(const row of result.items)host.append(describe(row))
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
