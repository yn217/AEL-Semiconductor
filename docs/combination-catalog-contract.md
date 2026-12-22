# M2 手動カタログ・適用性判定契約 v0.28（レビュー候補）
既存record.schema.jsonの10 kindは変更しない。v0.26の追加6 kindに4 kindを追加し、候補側は計10 kind。OpenAPI候補と派生DDLを同期。M2は手動登録、M3のelaboration/solverによる自動導出とは別。旧候補InteractionCaseにresourceBindingsを必須追加する非互換変更（未正式化の候補のみ）。旧案を無断移行しない。
## Python Core の検証候補

`combination_catalog.py` は明示入力された Domain、Resource、Observable、Operation の候補を
候補schemaと固定snapshot/profileに照らして検査する。重複観測位置、未解決参照、
クロックの不整合を依存先へ伝播する。型と範囲を確認した構造化InteractionCaseのみ同一性キーを計算する。
未解決のreset参照は後続契約が必要なため診断として残す。
手動プレビューからの自動推定、正本登録、承認は行わない。
`python -m unittest discover -s tests -p test_combination_catalog.py` で候補の固定ベクタと異常系を検査する。
同じ step・phase・観測点に異なる literal がある場合は `conflicting_observation` とし、
候補の同一性確定を保留する。同値の literal は競合にしない。別 profile の検証義務は
`unresolved_obligation` とする。式の意味同値は自動判定しない。

候補を実プロジェクトと照合するには、`catalog` と `cases` の配列を持つ JSON を
プロジェクト内に置き、`python sael.py --project PROJECT --format json combination-check --input analysis/candidates.json`
を実行する。各要素は候補 schema の該当 record とする。結果には入力 digest、snapshot、診断、
重複候補を含む。診断または重複候補がある場合は終了コード1、不正入力は2となる。
終了コード0は承認を意味しない。入力と正本は変更しない。
JSON形式のCLI出力は Workbench の「動作組合せ候補」→「構造化候補の検証レポート」で開ける。
ファイルはブラウザ内で読み込み、snapshot/profile が違う場合は表示しない。
版が一致してもレポートの真正性や承認は保証しない。元の入力 digest と診断を確認する。
`python tests/browser_combination_report.py` は版一致・不一致の表示を検査する。

### 構造化決定表の検査

`combination-check` の入力に任意の `tables` 配列を追加できる。`catalog` と `cases` は必須で、
決定表のみの場合は `cases: []` とする。軸・出力の観測点、domain、phase、原文参照、
局所 ID、selector、出力の literal 型と範囲を検査する。結果は `tables` に診断と条件総数を返す。
入力の lifecycle にかかわらず承認状態は `not_reviewed` とする。条件式の意味や
domainConstraints の成立は評価しない。限定試験は
`python -B -m unittest discover -s tests -p test_decision_catalog.py` を使用する。

検査済み候補の条件ページは
`python sael.py --project PROJECT --format json combination-check --input analysis/candidates.json --table-page DT-FIFO --start 0 --size 25`
で取得する。次の開始位置は応答の `tablePage.next` を使う。1ページは最大100行・2000セル・
4 MiBで、容量により行数が減る場合がある。Workbench の構造化候補レポートで条件と期待候補を閲覧できる。
各行は未承認で、制約の評価と検証実行は行わない。

## 1. DomainDefinition
componentRef/instancePath、clock location、edge、clockKind、resetRefs、根拠。IDはprofile内の局所edge基準。同じclock名・周波数でも別domainを同一とみなさない。resetRefsは40の後続ResetDomain正本が未対応のM2では空または明示参照候補とし、非空の未解決は診断。clock locationは既存Componentと手動Observableを照合。同期関係の自動推測禁止。
## 2. ResourceDefinition
資源種別、階層、identityAxes（有限の名前付き座標値）、domainRef。axisなしは単一資源（例 FIFO queue）。bank/entryなら軸名と許容値を明示。resourceBindingsはcase内label→resourceRef+coordinatesを一意対応。座標は全軸を1つずつ指定、範囲外を拒否。別labelでも同じresourceRef/座標なら同一資源。異資源判定は明示登録済みidentity範囲だけ。抽象資源やidentity不足はunknown。別ラベルだから別資源とはしない。occurrenceのresourceLabelsはbindingを参照しoperation.resourceRefsに含むこと。same/distinctの明示関係と登録座標の矛盾はCOMB-004。
## 3. ObservableDefinition
location={componentRef,instancePath,symbol}。snapshot/profile内で完全一致する登録を一意解決。曖昧・未登録ならunknown。role=input/output/internal/abstract_state、valueType=bool/integer/bits/text/unknown。integerのmin/maxは任意精度、逆転拒否。bits幅とlogicStates（2/4）を照合し2値へのX/Zを拒否。文字列0・整数0・bool falseは別。unknown型では値適合を確定しない。allowedPhasesにpre/sample/postを指定し、刺激はinput、抽象状態の初期条件はconditionとして登録。RTL実信号確認と手動観測点定義は別。M2では原文根拠を示し、動的な実装抽出はしない。
## 4. CaseAssessment
対象は決定表の全軸選択またはInteractionCase。axis=applicability/reachability/stimulus_legalityを分離。各axisに限定したvalue、理由、原文根拠、scopeDigest、previousAssessmentIdを持つ。同一target/axis/profileの鎖を作り、既存Reviewで当該recordの承認が有効な場合だけ反映。新規候補は現行判定を変更しない。分岐/循環、対象scopeDigestの不一致はunknownと診断。旧承認を現行に流用しない。到達不能判定は明示範囲内の人判断であり非有界証明ではない。applicability=excludedは独立した承認と除外根拠が必要。forbidden/unreachableだけで除外しない。未知資料だけを理由にした除外は拒否。除外は当該caseの適用分母からのみ、計画総数・履歴は保持。禁止刺激の拒否期待を消す除外は競合として要レビュー。既存Waiverと自動相互変換しない。
## 5. 参照・更新
全型はproject一意ID、profile、Component/Anchorを19に従い検査。catalogの意味変更は依存table/operation/case/plan/assessmentを再評価。参照中の削除拒否、deprecatedと置換候補を使う。GET /api/v1/combination/catalogはsnapshot/profile/cursor/limit/kind。書込は候補proposal、承認は正式統合後のReview。索引はcomb_record_kindを再利用。ResetDomain、実信号解決、scopeDigestの完全な依存展開、正式loader/Review統合は未決。fixtureのforbiddenは形式例でありFIFO仕様変更ではない。
