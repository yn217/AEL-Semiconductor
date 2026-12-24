// Candidate work-mode layout from issue #595 section 3/4 (UX-WF); not a formal spec.
// `support` says what the current viewer really backs: 'operable' (existing tab/panes),
// 'partial' (existing panes cover only part of the layout), 'unimplemented' (no UI).
export const WORK_CATEGORIES=[
  {id:'spec',label:'仕様',modes:['spec-authoring','spec-gap']},
  {id:'design',label:'設計',modes:['rtl-review']},
  {id:'verification',label:'検証',modes:['verification-plan','verification-impl','verification-result']},
  {id:'review',label:'レビュー',modes:['change-review']}
]

export const WORK_MODES={
  'spec-authoring':{label:'仕様作成',navigator:['要求一覧','機能仕様','未決事項'],left:'仕様エディタ',
    right:'関連仕様・設計制約',aux:'AI仕様作成支援',operations:['要求追加','条件定義','差分確認'],support:'unimplemented'},
  'spec-gap':{label:'仕様漏れ',navigator:['条件軸','動作定義','不足一覧'],left:'真理値表・動作組合せ',
    right:'仕様原文',aux:'未定義条件・AI判断',operations:['条件追加','組合せ生成','不足分類'],support:'unimplemented'},
  'rtl-review':{label:'RTL確認',navigator:['要求一覧','RTL階層','未リンク'],left:'仕様書',right:'SystemVerilog',
    aux:'関連箇所・AI意味比較',operations:['対応確認','リンク追加','不一致登録'],support:'partial',viewerTab:'rtl'},
  'verification-plan':{label:'検証計画',navigator:['検証観点','要求一覧','未検証'],left:'仕様書',right:'検証パタン',
    aux:'検証項目候補・不足',operations:['観点追加','パタン作成','期待値確認'],support:'partial',viewerTab:'pattern'},
  'verification-impl':{label:'検証実装',navigator:['検証パタン','UVM階層','SVA'],left:'検証パタン',right:'UVM・SVA・Checker',
    aux:'観測点・実装不足',operations:['刺激確認','Checker確認','対応付け'],support:'unimplemented'},
  'verification-result':{label:'検証結果',navigator:['実行履歴','FAIL','未実行'],left:'期待結果',right:'実行結果・ログ',
    aux:'波形・原因分析',operations:['差分確認','波形表示','再検証'],support:'partial',viewerTab:'evidence'},
  'change-review':{label:'変更レビュー',navigator:['変更一覧','影響要求','残件'],left:'変更前',right:'変更後',
    aux:'影響範囲・レビュー',operations:['差分移動','影響確認','再評価'],support:'unimplemented'}
}

export function modeLayout(id){
  const mode=WORK_MODES[id]
  if(!mode)return null
  return {...mode,id,operable:mode.support==='operable',usable:mode.support!=='unimplemented'}
}

// Derive the layout from the existing comparison pane kind; unknown kinds yield null, never a guess.
export function modeForViewerTab(tab){
  const id=Object.keys(WORK_MODES).find(key=>WORK_MODES[key].viewerTab===tab)
  return id?modeLayout(id):null
}

export function categoryOf(modeId){
  return WORK_CATEGORIES.find(c=>c.modes.includes(modeId))?.id||null
}
