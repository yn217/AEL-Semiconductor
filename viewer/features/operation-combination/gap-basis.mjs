const PROVENANCE={specification:'仕様由来',implementation:'RTL由来(推定)',mixed:'仕様とRTLの混在',none:'根拠アンカーなし'}
const REASONS={rtl_only:'RTL由来のみのため正本への承認に使えません。',
  specification_unit_not_fetched:'仕様原文が未取得です。',
  specification_unit_not_confirmed:'仕様原文が未確認または診断付きです。',
  implementation_unit_not_fetched:'RTL 原文またはアンカーが未取得です。',
  unknown_evidence:'根拠が不明です。',no_evidence:'根拠がありません。'}

export function basisLines(basis){
  if(!basis)return []
  const hasUnknown=!!(basis.unknownEvidence?.length||basis.unfetchedEvidence?.length||basis.unconfirmedEvidence?.length)
  const lines=['根拠由来: '+(basis.provenance==='none'&&hasUnknown?'未確定':PROVENANCE[basis.provenance]||basis.provenance)]
  const list=(label,ids)=>{if(ids&&ids.length)lines.push(label+': '+ids.join(', '))}
  list('取得済みの仕様',basis.specEvidence)
  list('RTL由来(推定)',basis.implementationEvidence)
  list('未取得のRTL由来(推定)',basis.unfetchedImplementationEvidence)
  list('未取得の仕様',basis.unfetchedEvidence)
  list('未確認の仕様',basis.unconfirmedEvidence)
  list('不明な根拠',basis.unknownEvidence)
  for(const [id,source] of Object.entries(basis.sourceRefs||{}))if(source)lines.push('原資料 '+id+' → '+source)
  const hasSpec=!!(basis.specEvidence&&basis.specEvidence.length)
  if(basis.approvable===true&&hasSpec){
    lines.push('仕様根拠があるため承認できます。')
  }else if(basis.provenance==='none'){
    lines.push('仕様根拠がないため承認できません。')
  }else{
    lines.push(REASONS[basis.reason]||'承認できません。')
  }
  return lines
}
