# v0.93 M2 型・状態・保存先の正式化候補
基準 `af34c13082a46422ddf59a4a08509a7ae60292bf`。REV-02A/B と XREV2-006/007/008/009/013/014 を対象に、現行ファイルの対応と残る差を記録する。既存の正式 Schema v1、OpenAPI、DDL、原文と RTL は変更しない。正式化には下記の未決解消・独立レビューと実行が必要。

## 1. 型と保存先
[機械可読対応表](../../tests/contracts/m2-contract-ownership-map.json)は **正本候補10 kind** と、正本に入れてはいけない読取り・実行型を区別する。現行 `record.schema.json` の10 kindとは別であり、候補側の schemaVersion=1 は現行 loader が読むという意味ではない。移行までは候補ファイルを隔離する。採用時は loader の許可型、参照先と権限、移行・巻戻し契約を同時に改版する。

|境界|所有者と再構築|
|---|---|
|DecisionTable / OperationDefinition / InteractionCase / ExplorationPlan / GapRecord / GapAction / カタログ3種 / CaseAssessment|採用後の正本候補。登録は draft から始まり、`lifecycle` 自体は承認の証拠にならない|
|Review / Waiver / EvidenceRun|既存の別正本。候補へ判断や実測を埋め直さない。Review の target が候補kindでも現行 loader が解決できるとは限らない|
|CaseEvaluation / CombGapView / CombMatrixCell|派生・読取専用。現行 snapshot と評価根拠を用いて生成、再索引可能。正本登録・汎用承認の対象外|
|CombPlanView と探索 run/item/attempt|plan は候補正本、run は永続作業DB、View は読取り合成。run/lease/request結果を索引再構築で消さない|
|仮置き書込／公開世代／リトライ|[v0.92 復旧案](../combination-analysis/m2-combination-integration-review.md)を継続。索引は派生。記録検索だけで source の公開点を代替しない|

同一 project 内のレコード ID、snapshot の profile、外部から渡された profile を区別する。snapshot 既定の profile と query/書込の profile が不一致なら scope を拒否し、他 profile の索引や run を流用しない。派生 `comb_record` が参照する既存 `record` 行について kind・revision・scope は Core でも突合する。FK は行の存在であって型の一致ではない。

## 2. 名前と状態の変換
|軸|候補の写像と禁止事項|
|---|---|
|仕様セル|CaseEvaluation の specificationState と comb_case_cell.specification_state は同じ5値。unknown と undefined、conflict と未レビューを潰さない|
|適用性・到達性・刺激合法性|CaseAssessment.axis 値は applicability/reachability/stimulus_legality。CaseEvaluation の公開 field は stimulusLegality。禁止だが拒否期待あり得る。到達不能や禁止を対象外と同一にしない|
|Gap|CombGapView.reviewState と disposition を別保持。accepted_risk は disposition であり実測 PASS や承認空欄の代用ではない。未承認 Action は現状態を進めない|
|探索|CombPlanView.state=not_started だけは run がまだ無い場合の公開状態。DB 行の state として保存しない。completed は run 終了。列挙・評価・レビューは progress の別フラグ|
|証跡の鮮度|対象・semantic digest・profile・snapshot が不一致の証拠は履歴で保持、現行の合否に混入しない。実行未実施／評価 unknown／レビュー未了は別|
|Action の型|既存 Review の decision=proposed は承認ではない。候補 Action の resolve は現行の再確認証跡がなければ拒否。旧版の承認を現行へ繰り上げない|
|ID と digest|DC- の行 ID は大文字hex、評価や Review の digest は小文字hex。画面ラベルも provenance fingerprint も ID の代用にしない。変換境界で勝手に文字ケースを変更しない|

## 3. 現ファイルに残る境界
1. **DB の FK と kind。** `comb_operation` の FK は同一 snapshot の `comb_record` の存在だけを見る。誤って GapRecord の ID を Operation として挿入する経路は DB 制約だけでは排除されない。Core で対象 kind、正本 revision、型別派生行の整合を検証し、SQL 側まで防御する場合の候補DDLを次工程で決める。
2. **HTTP の safe integer と DB INTEGER。** M2 候補 revision の上限は 9007199254740991。DB の正数制約だけではこれを保証しない。loader/API 境界で範囲検査し変換前に拒否する。巨大件数は canonical 十進文字列を保持し、旧APIの数値欄へ丸めて入れない。旧 v1 に上限を遡及しない。
3. **requestId の所有権。** 探索作業 DB の `work_request` はローカルの `(project_id, request_id)` を守るが、v0.92 の正本 journal と共有の一意性は単独では保証できない。採用候補は共通受付レジストリに project/request ID と actor/action/digest を先に束縛し、その予約に公開/作業DB結果を関連付ける。二つのDBの同時commitは仮定しない。クラッシュ後の予約解放・再送・認可の試験と正式DDLは未決。
4. **shape の一致は意味の同一性ではない。** 候補 Schema と OpenAPI component の同名構造、および選んだ enum の一致は機械比較できる。承認の有効性、priority、意味 digest、FK 先の kind、DB retry は別検査。既存ノーマライズ規則を無条件に統合しない。

## 4. 固定対照とゲート
[境界の固定ケース12件](../../tests/contracts/m2-contract-boundary-vectors.json)を設計対照とする。正常な参照同定、不正kind、別profile、派生型の書込み、提案のみの承認、旧証跡、projectを跨がない requestId、safe integer、合成状態の誤保存を分ける。正式移行前には旧10 kind の読み戻し互換、候補拒否、現行/候補の往復正規化、分離DBの実行と異常、権限・復旧の実機試験を行う。製品 loader/API、独立承認はいずれも未完了。
