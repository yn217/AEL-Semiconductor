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
    limitations:Array.isArray(r?.limitations)?r.limitations.map(String):[]
  }))
}

export function renderJudgmentList(doc,results){
  const make=(tag,text)=>{const e=doc.createElement(tag);if(text!==undefined)e.textContent=text;return e}
  const root=make('section');root.setAttribute('aria-label','AI判断一覧')
  const rows=judgmentRows(results)
  if(!rows.length)root.append(make('p','AI判断はありません。'))
  for(const row of rows){
    const card=make('article')
    card.append(make('strong',row.targetId+' · '+row.verdict),make('p',row.summary),make('small',row.model))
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
