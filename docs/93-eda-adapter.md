# 93 EDAツールAdapter v0.16

## 1. 範囲
P1。25/57/58/60/61/63を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: AdapterCapability, ImportManifest, RawArtifact, NormalizedEvidence。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
VCS、Xcelium、STA、CDC/RDC、Formal等を候補とし、対応版と正規入出力を宣言。独自バイナリを無断解析しない。

## 4. 処理・異常系
原本digest→format検査→正規化→診断→snapshot照合→冪等登録。未知属性は原本参照を残す。実行は別runnerと明示承認。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-93-01: 異版レポート、途中切断、単位差、重複import、tool errorを検出。
- SYS-93-02: 異snapshot/profileの混用を拒否。
- SYS-93-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-93-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。
