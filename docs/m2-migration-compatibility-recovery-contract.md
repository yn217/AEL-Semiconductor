# v0.97 M2 データ移行・互換性・障害復旧契約

状態: 正式化候補 / 基準 main `0bfa2b603e388144e84a777f5761abc06625a283` / 2026-12-17。
対象: DEV-001/019/020、SYS-94-01〜04、SYS-98-01〜04、MIG-D01〜07、BKP-D01〜07、M2-MODEL-04。既存 [94 スキーマ移行](94-schema-migration.md)、[98 バックアップ復旧](98-backup-recovery.md)、[DB統合](unified-storage-contract.md)、[v0.94 公開復旧](m2-request-publication-contract.md)、[v0.95 型付き参照](m2-typed-reference-storage-contract.md)、[v0.96 異常表示](m2-error-diagnostic-ui-contract.md) のM2接続条件を具体化する。現行製品、正式Schema/API/DDL、既存の原文・RTLを変更しない。本書の移行操作は採用前の候補で、live migration を許可するものではない。

## 1. 移行単位と保護対象

|領域|移行・復旧方法|破棄・上書き|
|---|---|---|
|仕様原文・RTL・検証コード、dirty入力|固定入力manifest、byte digest、元のパスと版を保存。管理外ファイルは読取のみ|移行のための原文変更禁止|
|既存正本10 kind / M2候補10 kind|別loaderでvalidate。正式採用後に合意した変換のみ|ID・履歴・根拠の無断付替え禁止|
|Review / Waiver / EvidenceRun / Proposal|それぞれの正本・意味digest・参照先・実行条件・承認主体を保持|変更された対象の旧承認やPASSを現行へ昇格しない|
|snapshot / immutable generation / head / pin|整合した集合と参照世代を保護。reader、run、export、history の pin を記録|現行+直前と全参照中世代の削除禁止|
|派生索引・FTS・描画cache|既存の原本から新領域へ再構築|再構築可能と検証済みの範囲のみ削除可能|
|exploration run/item/attempt/dependency/work_request|永続作業DBとして版別変換、全件・結果・履歴照合|索引再構築で破棄しない|
|v0.94 受付registry・公開intent・結果/tombstone|正本head・作業DBと整合した復旧点を記録、結果を照合|旧backup単独復元による受付ID再利用・結果消失禁止|
|AI質問/回答（採用後）|元版・根拠・候補履歴として別管理。認可・機密条件を確認|現行版への自動紐付け・自動外部送信禁止|
|UI設定|個人設定専用領域の互換移行|正本・承認・評価の移行とは分離|

Git commit は dirty file・未登録sidecar・外部証跡・work DB・受付registry のバックアップを保証しない。バックアップ対象外の artifact は参照のみ保存と明示し、完全復元可能と表示しない。

## 2. 版・互換性判定

版識別は project schemaVersion、record schemaVersion、API major、index format、work format、registry format、parser version、migration adapter version、UI settings format を別々に保持する。既存 integer schemaVersion をSemVer文字列へ無断変換しない。
- 派生索引の現行 index-v1.sql は user_version=1。旧M2候補と型付きM2候補は共に2。
- 永続workの旧候補 combination-work-state-candidate.sql と scope候補 combination-work-scope-candidate.sql は共に1。
- 従って user_version 単独で読み書き可否を判定してはいけない。候補 variant identifier、対応DDLのdigest、実DBの構造照合、対象project/DB role を合わせて判定する。application_id 導入は未承認であり、既存の0を誤って未知版と断定しない。

|組合せ|読取|書込・移行候補|
|---|---|---|
|既存v1正本→現行v1 reader|既存契約範囲|従来どおり。M2候補の型を強制追加しない|
|M2候補sidecar→v1汎用loader|非対応|拒否。候補専用隔離loaderが必要|
|既存v1 index→型付きM2候補|旧版の認可済み閲覧|索引の直接ALTERではなく承認済み正本から新DB生成|
|旧M2 index→型付き候補|既存世代として隔離閲覧可（対応readerのみ）|新規再構築。旧誤参照をコピーしない|
|旧work候補→scope候補|既知variantとして照合|停止後、backupから別DBへcopy/validate。未知値や不正参照で全体拒否|
|scope候補→旧work reader|互換性未証明|書込拒否。旧制約へ戻すことで誤参照を復活させない|
|未知版・未知variant・役割不一致|メタ情報と診断のみ|read-write拒否。バックアップ保護、対応版案内|

旧v1のrevisionにM2上限を遡及適用しない。移行先の型を採用する候補データでは safe integer 制約に適合しない値をエラーとし、丸めない。巨大ordinal/count はcanonicalな十進文字列、未確定件数はnullを保存。JSON形状、文字コード、改行、相対path、spanのbyte位置は別の検査項目。Schemaの追加必須fieldや意味の変換には明示的な変換契約が必要で、推測で補うときはdraft候補に留める。
正本の意味digestが不変と証明できない変換では、旧承認・旧証跡を履歴として保持したうえで再レビュー/再検証を要求。単なる物理索引版の変更は意味変更と同一視しない。

## 3. 移行計画・バックアップmanifest

以下は内部型の正式化候補。既存MigrationPlan/Journal/BackupManifest を置き換えず補足する。

- MigrationPlan: migrationId、projectId、source/target schema & variant、baseHead、sourceManifestDigest、work/registry watermark と digest、transformVersion、steps（readSet/writeSet、前後不変条件）、estimatedBytes、compatibility、unresolvedRefs、validationSpecDigest、planDigest。
- MigrationJournal: migrationId、planDigest、state、leaseEpoch、completedSteps（input/output digest、結果）、backupRef、stageRef、targetManifestDigest、observedHead、commitResult、lastDiagnosticRef。
- BackupManifest: backupId/formatVersion、固定head/project/profile/snapshots、対象ファイル相対path・役割・byteLength・sha256・required、各DB variant/consistent-cut marker、registry/reservation境界、含まない外部artifact/秘密、scopeDigest、検証report。
- RestoreReport: backupRef、対象project、preflight/整合性、欠落・hash不一致・未対応版、移行要否、後続受付差分、再索引状態、activation の実結果。

正本・作業・受付を別DBで管理するため、単一SQLite backupが全体整合時点であるという保証はない。停止状態で書込を遮断し、未確定intentとrunを解決、head/registry/workの整合したcutを固定し、各コピーの後にcutが不変か照合する。secret/認証情報は既定で含めない。バックアップmanifestはローカルの信頼済み記録とdigestを照合する。自己申告hashのみでは悪意ある置換や真正性は証明できない。外部から受け取ったarchiveはpath越境、絶対path、symlink/reparse point、case alias（Windows）、重複entry、容量・展開上限等を検査し別領域に展開。本番の真正性、権限、保存先機密条件は別受入事項。

## 4. 移行状態機械

|状態|必要条件と許可|
|---|---|
|planned|dry-run済み。差分、対象件数、必要容量、非互換、参照中世代を表示。正本・受付・work・headを変更しない|
|quiesced（候補細分）|人の承認・排他、旧writer/reader戦略、queued/running/pausing/canceling停止、leaseと未終了attempt解決、registry未確定intent解消。外部編集を再検知|
|backed_up（候補細分）|整合cut、検証済みbackup、復元可能性の確認後。SQLite稼働中のDB本体ファイルだけコピーしない|
|staged|同一filesystemの未公開領域へ変換。元のDB/正本に書かない。新アダプタで型検査、明示列copy|
|validated|schema/型/参照/件数/意味digest/履歴/受付/世代の検査済。候補結果を読取試験|
|publishing|最新head/work/registryのcut・policy・認可・lease epochを再照合。v0.94の公開単位とCASに従う。複数ファイルrenameを原子性とみなさない|
|committed|公開点と同一結果の永続化を観測。新しい作業・承認を許可|
|rolled_back|公開前の未変更が確認できた場合のみ。元DBを保持、未公開stageを隔離|
|failed / recovery_required|不正・不明の理由を保存。後者は新規書込停止。UIは成功/未保存を推測しない|

quiesced/backed_up は94の論理stateを補う段階候補（正式enum未変更）。同一planDigestでの再試行は入力cut、stageのdigest、完了stepを再検査。異なれば新plan。既存stageを無条件overwriteしない。未検証または途中失敗のstageは存在しても有効ではない。
公開対象の複数永続DBを一つのactivation manifestで参照する案を正式採用時に比較する。必要な registry DDL、work operationIdとの関連、headとDBハンドルの切替、旧プロセスの排除、manifest更新の耐久性は未解決。採用前は本番書込可能状態へ移さない。

## 5. scope付きwork DBへの移行対照

[隔離試験runner](../tests/contracts/check_m2_migration_rehearsal.py) は既存2候補DDLを用い、ファイル型SQLiteで移行をリハーサルする。製品用migration CLIではない。
1. 既知の旧候補構造・user_versionを確認し、integrity_check/foreign_key_check、停止状態を確認。既存manifestの確認は製品実装の責務。
2. SQLite backup APIで別ファイルへコピーし、検証済みbackupのSHA-256を照合。WALにcommit済みの行を含めることを確認。
3. v0.95 scope候補DDLで空stageを作成。旧5表をrun → item → attempt → dependency → work_requestの順に、明示列とbind parameterでトランザクション内に転写する。
4. 全表行・型・値の比較、FK・整合性・既知target構造を確認する。別projectの受付、safe integer外のrevision、fractional revision等は一括拒否し、旧行を勝手に修復しない。
5. commit後に再検査。とりわけ work_request の request_id/digest/response、全attempt、frozen_input_json、巨大十進文字列を保持。移行したstageを返すだけで**活性化しない**。
6. 旧leaseは新しい実行の認可に転用しない。保存済みattempt履歴は保持。製品側でepoch fence、依存DAG、計画版、snapshot/profile/digest、数値の意味、registry照合、作業結果鮮度を検査する。runnerのJSONは合成fixtureであり正本schemaの有効性は保証しない。

制約の追加によって既存不正データが移行不能になることは、移行失敗として可視化する。不正行の削除・ID修正・project付替え・revision丸め・旧受付の消去で成功扱いしない。修復が必要なら、独立レビューされた新planと原データ保存を要求。

## 6. 障害注入・復旧判定

|停止/破損箇所|起動時の観測|処理|
|---|---|---|
|dry-run/backup途中|検証済みbackupなし、旧head|未完了backup隔離、再試行。旧正本維持|
|backup完了後、stageなし|旧head、cut一致|同plan再開候補。cut変化なら新plan|
|table copy中または検証前|旧head、stage未検証|stageを採用しない。ローカルトランザクションrollback。再構築候補|
|stage commit後、公開前|旧head、stage完全|認可・cut・manifest再検証後に公開候補|
|publish intent後、head未変更|旧headが確認可|未公開扱いで安全に中断または同intent再開|
|head切替後、registry result未確定|新headとmanifest一致|公開済み結果を復元、再公開禁止|
|head切替後、索引失敗|正本新head、index旧版/なし|index_pending。同じ新headを再索引。旧正本へ戻さない|
|head新だがmanifest破損/第三head|整合性不明/競合|recovery_required、書込停止。旧headの自動上書き禁止|
|work結果あり、registry未確定|同operationIdの効果確認可|元result復元、再実行禁止|
|registry/下流観測不能|副作用の有無不明|結果不明表示、隔離/復旧。新request発行禁止|

ファイル型SQLiteのプロセス終了による単一トランザクション復旧は、複数DBの同時commitや電源断の耐久性を証明しない。Windowsのopen reader/replace/lock、fsync・directory metadata、電源断、OS差、共有FS、権限・容量不足、複数writerは実試験まで未保証。共有FSは既定非対応を維持。

## 7. 旧版復元・退役とUI

- バックアップの取得後に受付済み/公開済み結果が増えていれば、旧backup単独で同一projectを上書きしない。最新の受付/変更台帳を安全に照合し完全に復元するか、別領域の読取専用復旧として明示する。欠落のため復旧不能なら書込停止。任意の旧版への強制downgradeはしない。
- 正本復元は別領域で manifest/path/hash/schema/参照/認可を検査し、必要な移行を経て比較、正式承認後のcutover。既存projectを置換する場合は事前backupと明示承認。古い証跡は再評価。
- GCは現行+直前、run、review/evidence、export/history/readerのpin、未解決journalから到達可能な世代を保護。mark→参照再確認→隔離→削除。pin/GCと新規readerの競合は実受入前に規約確定。未検証の世代消去は禁止。
- Workbenchは移行対象、版、dry-run差分、件数、容量、backup検証、unsupported理由、進行段階、現在の閲覧版、書込可否を表示する。途中停止はv0.96異常状態へ。既存左右ペイン・関連線・選択・AIドック配置は維持。旧snapshotのリンクを現行へ偽装しない。ユーザーが移行を明示承認していない限り起動時の自動移行・外部送信は禁止。

## 8. 試験・正式移行ゲート

`python3 tests/contracts/check_m2_migration_rehearsal.py` を SQLite 3.55.0 で実行し14テスト成功。全5表の保持、再実行時既存stage保護、別projectの旧受付、範囲外revision、fractional revision、未知版/同版異構造、active run/lease/open attempt、backup改変、各5表コピー直後の例外、WAL commit含有、子プロセス強制終了と単一DB rollbackを確認。元DBが不変であることを通常リハーサルでSHA-256比較した。プロセス終了試験はOS電源断ではない。テスト中の全DBは一時ディレクトリ内の合成fixtureであり、本番データを扱っていない。

未実行/未閉鎖の受入候補（ローカルID）:

|ID|範囲|要求される証跡|
|---|---|---|
|MIG-E01|実正本10 kindと候補10 kind、旧reader|版別往復・参照・digest・意味承認の独立照合|
|MIG-E02|dirty input、外部artifact、backup真正性/path/機密保護|実ファイル破損・越境・容量不足対照、復元report|
|MIG-E03|registry/work/正本の整合cutと公開後応答断|受付一致、二重適用なし、未確定時の書込停止|
|MIG-E04|Windows/Linuxの停止・再起動・電源断・open handle|durabilityとheadの旧/新/隔離判定|
|MIG-E05|実ブラウザの移行UI、旧版閲覧、関連線|範囲・版・入力draft、異常表示のE2E|
|MIG-E06|旧版復元と後続受付、世代pin/GC競合|履歴・tombstone・参照中世代の消失なし|
|MIG-E07|大規模データ、容量、RPO/RTO|データ規模・環境・計測条件、所要時間・許容損失の合意|
|MIG-E08|正式版採用と非互換時のrollback/復元手順|独立レビュー、承認、復旧リハーサル|

正式移行の判定には上記の実行と独立承認が必要。v0.95/96の隔離試験や本書14件の成功だけでは製品移行・M2リリース完了としない。次の整合課題は検証結果と承認・証跡の統合（v0.98候補）。
## M2 派生索引の実装

`contracts/db/combination-index-v2.sql` を新規ステージ用の正式 DDL とする。
正規 M2 レコードがある snapshot は構築時に型付き参照索引を生成する。
決定表の全組合せは展開せず、評価をページ単位で行う。Gap の初期索引は
candidate/open とし、承認を推定しない。

移行は旧 DB を読み取り専用で開き、行を分割コピーして照合する。
切替には元 DB とステージの SHA-256 が一致する移行記録を要する。
変更済み DB、稼働中の WAL/journal、記録不一致は拒否する。
切替と rollback は書込停止・排他を確保したローカル環境で実施する。
ハッシュは真正性や排他を保証しない。旧 DB は .migration-prev に保持する。旧方式の .prev は移行 receipt のハッシュと一致する場合に限り復旧に使用する。通常の snapshot .prev は移行で上書きしない。

新規の派生索引は `sael --project PROJECT index --combination-db .sael/m2-index.db`
で生成できる。既存ファイルは上書きしない。既存 DB の移行は
`index_migration.migrate_index` で別ファイルへ作成し、排他確保後に
`activate` を使用する。切替後の変更が検出された場合、rollback は拒否する。
