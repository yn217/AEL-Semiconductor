# 99 総合評価用SoCプロジェクト v0.16

## 1. 範囲
P1。22/31/54/66を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: FixtureManifest, Oracle, Mutation, IntegrationScenario。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
既存同期FIFOと4複雑IPを再利用する仮想SoCを提案。Host AXI、DMA、NoC、L2 MSHR、CDC FIFOを階層接続。仕様・RTL・SVA/UVM・波形・回路図・独立oracleを段階整備。

## 4. 処理・異常系
正常対照と故障注入を分離。幅不一致、reset順序、credit漏れ、ordering違反、仕様欠落、stale証跡を個別注入。期待結果を実装抽出値から作らない。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-99-01: 各故障を単独検出し正常対照の誤報を記録。未作成RTL/未実行証跡をDEMOと区別。
- SYS-99-02: 異snapshot/profileの混用を拒否。
- SYS-99-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-99-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。
