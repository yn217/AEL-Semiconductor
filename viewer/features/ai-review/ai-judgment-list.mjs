// Read-only list of AI judgments and their grounds. No input, network or approval path.
const VERDICTS={supported:'現入力で支持',contradicted:'反証候補',insufficient:'判断材料不足'}

export function judgmentRows(results){
  return (Array.isArray(results)?results:[]).map(r=>({
    targetId:String(r?.targetId??''),
    verdict:VERDICTS[r?.verdict]||'未判定',
    summary:String(r?.summary??''),
    model:'自己申告 '+String(r?.modelId??'不明'),
    grounds:(Array.isArray(r?.findings)?r.findings:[]).map(f=>({
      label:[f?.severity,f?.category].filter(Boolean).join(' · '),
      issue:String(f?.issue??''),quote:String(f?.quote??''),
      location:f?.artifactId&&f?.span?f.artifactId+' L'+f.span.startLine+'–'+f.span.endLine:'根拠位置なし（未解決）'
    })),
    limitations:Array.isArray(r?.limitations)?r.limitations.map(String):[],
    freshness:freshnessNote(r?.freshness),
    reask:r?.reask&&typeof r.reask==='object'?
      '再評価候補（未送信・未承認）· 旧判断は保持 · 理由 '+String(r.reask.reason??''):''
  }))
}

const FRESH_STATES={stale:'旧版の判断（stale）',unknown:'鮮度不明',fresh:'現入力と一致'}
function freshnessNote(f){
  if(!f||typeof f!=='object')return null
  const state=FRESH_STATES[f.state]?f.state:'unknown'
  const list=a=>Array.isArray(a)?a.map(String).join(', '):''
  const parts=[FRESH_STATES[state]]
  if(list(f.changed))parts.push('変更された入力 '+list(f.changed))
  if(list(f.missing))parts.push('未確認の入力 '+list(f.missing))
  return {state,text:parts.join(' · ')}
}

export function renderJudgmentList(doc,results){
  const make=(tag,text)=>{const e=doc.createElement(tag);if(text!==undefined)e.textContent=text;return e}
  const root=make('section');root.setAttribute('aria-label','AI判断一覧')
  const rows=judgmentRows(results)
  if(!rows.length)root.append(make('p','AI判断はありません。'))
  for(const row of rows){
    const card=make('article')
    card.append(make('strong',row.targetId+' · '+row.verdict),make('p',row.summary),make('small',row.model))
    if(row.freshness){
      const note=make('p',row.freshness.text);note.dataset={freshness:row.freshness.state}
      card.append(note)
    }
    if(row.reask)card.append(make('small',row.reask))
    for(const g of row.grounds){
      const item=make('section')
      item.append(make('p',g.label+' · '+g.issue),make('blockquote',g.quote),make('small',g.location))
      card.append(item)
    }
    if(row.limitations.length)card.append(make('small','制約 · '+row.limitations.join(' / ')))
    root.append(card)
  }
  return root
}
