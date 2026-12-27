# 94 スキーマ移行・互換性 v0.16

## 1. 範囲
P0。19/20/28を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: SchemaVersion, MigrationPlan, MigrationJournal。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
正本schemaと派生index版を分離。major非互換は明示移行、minor追加は互換性試験。未知必須項目は拒否、未知任意項目は保持可能性を明示。

## 4. 処理・異常系
dry-run→backup→一時領域変換→参照/件数/digest検査→原子的切替。失敗時旧版保持。ID・承認履歴・証跡を保存。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-94-01: 旧版fixture移行、途中停止、未知新版拒否、再実行冪等を確認。
- SYS-94-02: 異snapshot/profileの混用を拒否。
- SYS-94-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-94-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。

## 8. 詳細実装契約 v0.24（レビュー案）
### 8.1 版管理
正本record schemaVersion（現行整数1）、project schemaVersion、API major、派生index formatVersion、UI設定formatVersionを別管理。minor/majorは互換性の分類であり現行整数schemaを無断でSemVer文字列へ置換しない。未知フィールドは19の厳密schemaに従い拒否、拡張保持は将来契約で明示。派生indexは再構築可能、正本と承認履歴は移行対象。
MigrationPlan {id,sourceVersions,targetVersions,sourceManifestDigest,steps[],affectedRecords,estimatedBytes,compatibility,diagnostics}。MigrationJournal {id,planDigest,state,completedSteps,stagingRoot,backupRef,preDigest,postDigest?}。各stepに変換関数版、対象kind、前後の不変条件、可逆性を記述。
### 8.2 処理
dry-runで変換対象/件数/差分/必要容量/非互換を表示。人の確認と排他lock取得→現行digest再照合→検証済みbackup→同一filesystem内のstaging→変換→target schema・参照・ID・履歴検査→承認意味digest照合→公開。承認対象の意味が変化した場合は旧承認を残し再レビューを要求。ファイル単位renameを複数実行しただけで原子的切替と称さない。複数ファイルの切替はjournalと回復可能な世代管理、または明示停止下の復旧手順をDEV-001/実装試験で選定。
### 8.3 異常・再開
state=planned/staged/validated/publishing/committed/rolled_back/failed。起動時に未完了journalを検出し、旧世代維持または検証済み世代の復旧を行う。中途半端な版をread-writeで開かない。再実行はplanDigestとstepの入力/出力hashを照合。新schemaの強制downgradeは不可。派生DBのみ更新失敗なら正本を変えず再索引。CLI migrate --dry-run等は追加候補で20の既存コマンドとは区別。
既存05/11/19/20の規範を維持。未確定の拡張型は正式契約レビューを経る。
### 8.6 詳細受入（未実行）
- MIG-D01: dry-runで全正本hash不変。
- MIG-D02: 未知schemaVersion拒否。
- MIG-D03: 途中停止で混在世代公開なし。
- MIG-D04: 移行後ID・参照・履歴維持。
- MIG-D05: 意味変更した承認は要再レビュー。
- MIG-D06: 同plan再実行で重複なし。
- MIG-D07: 派生DB破損から再構築。
