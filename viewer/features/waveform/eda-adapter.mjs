// Read-only presentation of the existing EDA evidence contract.
const element=(tag,text='')=>{
  const node=document.createElement(tag)
  node.textContent=text
  return node
}
const shown=value=>value===undefined||value===null||value===''?'未判定':String(value)
const list=values=>Array.isArray(values)&&values.length?values.join(' · '):'未取得'

export function renderAdapterOverview(view){
  const root=element('section')
  root.dataset.edaOverview=''
  root.append(element('strong','EDA Adapter · 読取専用'),
    element('p','外部実行は別の明示承認済み runner が必要です。要求全体の判定は未判定です。'))
  if(!view){root.append(element('p','Adapter メタデータは未取得です。'));return root}
  root.append(element('p','要求 metric '+list(view.requestedMetrics)),
    element('p','取得済み '+list(view.acquiredMetrics)),
    element('p','未取得 '+list(view.missingMetrics)))
  const details=element('details'), summary=element('summary','ツールと対象範囲')
  details.append(summary)
  for(const run of view.runs||[]){
    const item=element('article')
    item.dataset.edaRun=run.runId
    item.append(element('strong',shown(run.tool?.name)+' · '+shown(run.tool?.version)),
      element('p',shown(run.runId)+' · '+shown(run.state)),
      element('p','対応状態 '+shown(run.capability?.status)),
      element('p','対象範囲 '+list(run.scopes)),
      element('p','取得 metric '+list(run.acquiredMetrics)))
    details.append(item)
  }
  if(view.omittedRuns)details.append(element('p','未表示の実行 '+view.omittedRuns+' 件'))
  root.append(details)
  return root
}

export function renderAdapterRow(row,readSource){
  const c=row.constraint||{}, m=row.measurement, card=element('article')
  card.dataset.edaRequirement=shown(row.requirementId)
  card.append(element('strong',shown(row.requirementId)+' · '+shown(c.id)+' · '+shown(row.status)),
    element('p',[c.metric,c.operator,c.value,c.unit].map(shown).join(' ')),
    element('p','要求範囲 '+[c.scope,c.mode,c.corner,c.domain].map(shown).join(' · ')))
  if(!m){card.append(element('p','測定 metric 未取得'));return card}
  const tool=row.provenance?.tool
  card.append(element('p','ツール '+shown(tool?.name)+' · '+shown(tool?.version)),
    element('p','実行 '+shown(row.runId)+' · '+shown(row.runState)),
    element('p','対象範囲 '+[m.scope,m.mode,m.corner,m.domain].map(shown).join(' · ')),
    element('p','原値 '+shown(m.value)+' '+shown(m.unit)+' · '+shown(m.method)),
    element('p','正規化値 '+(row.value===undefined?'未判定':shown(row.value)+' '+shown(row.unit))))
  if(row.margin!==undefined)card.append(element('p','余裕 '+shown(row.margin)+' '+shown(row.unit)))
  if(row.reasons?.length)card.append(element('p','診断 '+list(row.reasons)))
  if(m.artifactId&&m.contentHash&&Number.isInteger(m.sourceLine)&&m.sourceLine>0){
    const source=element('button','報告原文 L'+m.sourceLine), quote=element('pre')
    source.onclick=async()=>{
      try{quote.textContent=await readSource(m)||''}
      catch{quote.textContent='原文を取得できません。'}
    }
    card.append(source,quote)
  }
  return card
}
