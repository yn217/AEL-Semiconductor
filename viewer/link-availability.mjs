// Explain absence using only indexed facts. A missing preview is not evidence
// that a link is absent, and a candidate is never treated as approved.
export function rtlAvailability(impact,requirement){
  if(impact.followAnchor)return {state:'approved',label:'承認済み RTL 関連範囲'}
  if(impact.previewAnchor)return {state:'candidate',label:'RTL 候補のみ · 未承認'}
  const total=impact.targetCount??impact.targets?.length??0
  if(total){
    if(impact.targets?.some(t=>!t.anchor?.valid))
      return {state:'unresolved',label:'RTL 関連範囲に未解決のアンカーがあります'}
    return {state:'inactive',label:'利用可能な承認済み RTL 関連範囲がありません'}
  }
  if(requirement?.outOfProfileRtlLinkCount)
    return {state:'profile',label:'現在の profile 外に RTL リンクの登録があります（状態未評価）'}
  return {state:'missing',label:'この要求に RTL リンクはありません'}
}
