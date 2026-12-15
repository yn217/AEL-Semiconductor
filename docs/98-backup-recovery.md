# 98 バックアップ・障害復旧 v0.16

## 1. 範囲
P0。20/28/32/94を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: BackupManifest, RecoveryJournal, RestoreReport。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
正本、sidecar、承認履歴、必要証跡、設定を分類。派生indexは再構築可能。backupはdigestとschema版を持ち秘密を既定除外。

## 4. 処理・異常系
整合snapshot→一時backup→検証→確定。restoreは別領域で検査後に切替。破損・容量不足・途中停止時に旧正本保持。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-98-01: 書込中断、破損index、欠落artifact、旧版backup復元を試験。RPO/RTOは実測後に決定。
- SYS-98-02: 異snapshot/profileの混用を拒否。
- SYS-98-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-98-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。
