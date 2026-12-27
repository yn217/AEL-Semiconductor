# 24 検証網羅性・抜け漏れ判定アルゴリズム v0.5

CLIでは `python sael.py --project examples/sync_fifo --format json coverage --by obligation` を実行できる。`--by` は `requirement`、`obligation`、`pattern`。複数の現行runがある場合は `--run RUN-ID` で基準を指定する。分母は登録義務と義務未登録の受入条件。未登録の追加観点を自動列挙した結果ではない。未承認の対応、旧版・DEMO証跡、未承認NAは充足として数えない。測定functional coverageは別証跡が必要で、未取得時はnullを返す。

09/14/15を具体化する。網羅率は定義済み要求/条件/観点に対する評価であり、未知の仕様漏れがないことの証明ではない。MVPは手動登録済み義務の検査、M3以降に条件分割、M4以降にAI候補を導入する。

## 1. 評価対象と分母の固定

単位は (requirement leaf, acceptance criterion, profile, viewpoint, partition)。
partitionは条件の意味が重複しない識別子を持つ。MVPのVerificationObligation IDがpartitionを識別し、conditionに根拠を明記。profileは選択中の1構成。composite/informativeは分母に入れず親へのrollupだけ行う。
各leaf acceptanceに対して共通観点と適用IPテンプレートを列挙する。適用判定はapplicable/NA/undecided。未登録はnot_assessedとして未決の一種とし、NAへ自動変換しない。NAには根拠と有効な承認が必要。
レビューに使用した要求/テンプレート/構成のdigestを固定。テンプレート変更で新たな判定が必要になったら差分を出す。適用未決の数が増えた場合、従来のcoverageと直接比較しない。

## 2. 条件分割

|対象|分割の例|
|---|---|
|Boolean入力|0/1。X/Zは仕様定義がある場合に別|
|数値/幅/深さ|合法範囲、端点、端点前後、無効値|
|資源|empty、1、middle、MAX-1、full|
|状態|各合法状態、合法遷移、禁止/未定義遷移|
|同時要求|イベント組合せ、同時解放/獲得、優先順位|
|時間|受理前、同edge、更新後、次edge、遅延範囲|
|構成|合法profile、feature、parameter組合せ|
|非同期|domain、相対クロック比、reset順序、停止再開|
同値クラスの判定根拠を仕様に求める。pairwiseを機械的に全組合せの代替にしない。仕様で義務化された高次競合、順序性、境界条件を優先。
到達不能を除外する場合は形式解析、設計レビュー等の根拠を要求。解析不能ならundecided。
条件が互いに排他的であることを自動証明できない場合は「重複候補」。意味の重複をテキスト一致だけで確定しない。

## 3. 義務からcheckpointへの対応

義務ごとに必要な観測、期待、時点、手段を定める。1パタンに複数checkpoint可。checkpointごとにobligationRefsを持ち、Pattern.requirementsと一致させる。義務に対して複数パタンを要求する場合はMVPでは独立義務に分割（将来はall/any/k-of-nの集約を明示）。
計画上の充足には以下が必要:
- 義務がapplicable。
- 対象の受入条件が承認済みの現行版。
- その義務を参照する少なくとも1つの現行承認済みパタン。
- checkpointの条件、期待、観測、時点が記述され、承認範囲が義務をカバー。
単なるobligationRefsの存在は意味的充足を証明しない。未レビューの対応はcandidateとする。

## 4. 5種類の集計

A=適用済み義務、U=未決/未判定義務、N=承認済みNA。
P=計画充足の義務、I=必要な実装リンクが承認済みかつ解決済みの義務、E=現行版の全必須checkpointが評価済みの義務、S=現行版の必須checkpointがすべてPASSの義務。IはP内、E/Sは必要条件を別途満たした義務の集合。適用手段ごとに必須証跡（simulation/formal/static/inspection）を宣言する。
|指標|計算|
|---|---|
|適用判断率|(A+N)/(A+N+U)|
|検証計画充足率|P/A|
|実装リンク充足率|I/A|
|実行・評価完了率|E/A|
|現行合格率|S/A|
測定Functional Coverageは外部EDA由来のhit/eligible bins、測定条件、除外、構成を表示し上記と別軸。分母0はN/A、率は整数件数も必ず表示。未決が存在する場合は「全条件評価済み」を禁止。FAILと未実施は分離。
例: A=20,U=4,N=6,P=16,I=12,E=9,S=7。適用判断26/30=86.7%、計画80%、実装60%、評価45%、合格35%。評価済み内PASS率7/9は補足値であり現行合格率35%と混同しない。

## 5. 判定手順

```text
for each applicable leaf acceptance and selected profile:
  enumerate required viewpoints / partitions
  classify applicability (missing => undecided)
  resolve obligation references
  collect current reviewed checkpoint mappings
  classify plan coverage
  validate implementation anchors and role completeness
  collect matching evidence by snapshot/profile/checkpoint
  classify evaluated/pass/fail/incomplete/stale
  emit missing obligation or checkpoint with reason
```
runの選択ポリシーは現行入力digestに一致するrunを候補とし、人が指定する基準runまたは明示された集約規約を使用。複数runを勝手に合成しない。PASSのrunだけ選んでFAILを隠さない。合格の根拠と他runのFAILを同時に表示可能にする。

## 6. 検証不足の分類

|ID|状態|修正対象|
|---|---|---|
|GAP-01|未抽出/複合要求|仕様分解|
|GAP-02|受入条件不足/未定義|仕様作成者|
|GAP-03|観点適用未決|検証計画|
|GAP-04|条件分割不足候補|検証計画|
|GAP-05|義務にパタンなし|パタン作成|
|GAP-06|期待/観測/時点不足|パタン詳細|
|GAP-07|刺激またはChecker未リンク|UVM/SVA実装|
|GAP-08|関連付け候補・未承認・欠損|トレースレビュー|
|GAP-09|未実行/判定なし|検証実行|
|GAP-10|旧版/構成違い|再検証|
|GAP-11|FAIL|設計/検証の原因調査|
|GAP-12|重複/矛盾候補|仕様/パタンレビュー|
GAP-01/04/12の意味評価は候補であり、自動判定確定と表示しない。

## 7. Workbench
Verification Planの上部は要求数/義務数/未決/不足の件数。行選択で左に仕様の該当条件、右に義務・パタン・期待を表示。タブで検証計画/実装/証跡の不足を切替、各セルから根拠へ移動。分母の内訳をクリックで一覧展開。未決の条件をNAとして非表示にしない。

## 8. 受入
CPL-AT-01: 上記数値例を再現、分母0や親子重複計上なし。
CPL-AT-02: 未登録観点を未決として表示、NA承認期限切れを検出。
CPL-AT-03: 1パタンに2義務、2checkpointの対応を個別判定。
CPL-AT-04: 旧版PASS、同構成FAIL、DEMOの混在でも誤集計なし。
CPL-AT-05: FIFOの12条件表の一行を削除した場合に不足を発見（定義済み義務を使用）。
CPL-AT-06: 仕様の条件変更時に旧分母/旧合格を現行として扱わない。

## 9. 画面の集計と対象外承認

検証マトリクスの適用判断、計画、実装リンク、実行評価、現行合格は全体の集計を使用する。行のページ取得とは独立した `GET /api/browse/<snapshot>/matrix-coverage` で取得し、保持中のスナップショット単位で集計を再利用する。分母がゼロの場合は N/A と表示する。

対象外（NA）は現行の義務に対する承認レビューがある場合に限り承認済みとする。義務の reviewId が null の場合は現行レビューを参照し、指定されている場合はその ID の一致も要求する。未承認の申請は適用未決として集計する。レビューの有効性は対象の digest と構成に対して検証する。

## v0.31 検証義務抽出・網羅性台帳
[詳細仕様](verification-obligation-discovery-contract.md)。 原文棚卸し、17観点ID、条件分割、永続キュー、独立レビュー、分母と完了ゲートを定義。候補契約、正式統合・試験未済。
