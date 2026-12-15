# 89 半導体共通IR詳細 v0.16

## 1. 範囲
P0。12/13/19/35を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: DesignUnit, Instance, Port, Signal, Expr, Operation, Resource, Domain, SourceAnchor。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
仕様意図、構文、elaborated構造、実行証跡を別レイヤに保持。instance pathとdefinition IDを分離。型は幅、符号、4-state、配列、単位、domainを持つ。未知型を暗黙補完しない。

## 4. 処理・異常系
参照整合性→型検査→階層検査→原文対応→正規化。正規化前の原文と変換根拠を保存。循環は接続グラフでは許容し、階層包含では拒否。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-89-01: 同一moduleの2 instance、異parameter幅、部分slice、未解決blackboxを区別。
- SYS-89-02: 異snapshot/profileの混用を拒否。
- SYS-89-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-89-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。
