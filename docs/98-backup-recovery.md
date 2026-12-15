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

## 8. 詳細実装契約 v0.24（レビュー案）
### 8.1 対象
BackupManifest {backupId,formatVersion,createdAt,projectId,snapshotRefs,schemaVersions,files[],excludedRefs,scopeDigest}。file {relativePath,kind,byteLength,sha256,required}。kind=source/sidecar/review/evidence/config。派生indexは任意で再構築可。秘密・認証情報・キャッシュは既定除外。外部artifact参照のみを保存する場合は原本未同梱と明示し復元可能性を区別。Git commitだけではdirty fileや外部証跡のbackupとみなさない。
### 8.2 Backup
scopeと容量を提示→整合版固定/書込制御→stagingへ複製→manifest生成→全hashと参照確認→確定。作成中の入力変更は検出して失敗または明示再実行。中断backupをvalidとしない。保存先の機密条件を97で確認し外部送信は無断で行わない。
### 8.3 Restore
RestoreReport {backupRef,targetRoot,preflightStatus,missingFiles,invalidFiles,versionIssues,validationResult,activationState}。既存projectへの上書きは明示承認と事前backup。別領域へ展開→path/hash/schema/ID/参照検査→必要に応じ94の移行→再索引→比較→世代切替。失敗時は旧project維持。index破損のみなら正本再構築を優先。容量不足・権限・途中停止はRecoveryJournalに残す。RPO/RTOは測定対象として記録し数値未確定。復元後も旧runの鮮度は入力digestから再判定し自動PASSにしない。
既存05/11/19/20の規範を維持。未確定の拡張型は正式契約レビューを経る。
### 8.6 詳細受入（未実行）
- BKP-D01: dirty sourceを対象に含めるか明示。
- BKP-D02: 中断backupは無効。
- BKP-D03: hash破損でactivation拒否。
- BKP-D04: 容量不足で旧project維持。
- BKP-D05: 秘密は既定除外。
- BKP-D06: 旧版backupを94と連携。
- BKP-D07: index再構築結果一致。
