# v0.94 M2 共通受付・公開復旧詳細（正式化候補）
v0.92/0.93の未決事項を具体化する。REV-02B、REM-019/020/025/030。既存正式schema/API/DDLは変更しない。
## 1. 共通受付
project単位のdurable registryを正本公開と探索操作の共通入口とする。RequestReservation {projectId,requestId,actorRef,action,canonicalInputDigest,baseHead,policyRevision,operationId,state,resultRef,leaseEpoch}。project/requestId一意。認可後に予約を原子的に取得。同一actor/action/digestの再送は同一operationを参照し、別actorには保存内容を返さない。異digest/actionは競合。認可失効時は結果も返さない。requestIdの期限切れ再利用は禁止し、payload削除後も必要な最小tombstoneを保持する候補とする。
## 2. 状態と所有権
reserved→intent_durable→effect_pending→effect_observed→committed。rejected/failed/recovery_requiredを別管理。探索pause等は作業DBにoperationId一意の結果を記録、正本公開はimmutable generationとheadを使用。registryと別DBの同時commitを仮定しない。registryの結果未確定でも下流の同一operationIdを照合し、再適用を防ぐ。状態遷移はepoch付きCAS。旧workerは結果採用不可。
## 3. 公開手順
認可・base revision・型・参照・profileを検証→intent永続化→候補世代を生成→manifest検証とdurability確認→単一writerでhead CAS→結果記録→索引更新。公開前に成功を返さない。公開後の索引失敗はindex_pendingとして同じ世代を再索引。head切替後に別操作を許すのは先行intentの確定後。ファイルシステムのatomic renameだけで電源断耐性を保証しない。Windows/Linuxのflush、directory metadata、lock、共有FS可否をDEV-001で検証。
## 4. 復旧表
|観測|処理|
|---|---|
|予約のみ、下流intentなしを確認|同じoperationIdで再開候補|
|head=base、候補世代完全|認可・policy・lease再確認後に公開候補|
|head=base、候補破損|未公開世代隔離、失敗記録|
|head=予定世代、manifest一致|結果復元、再公開禁止|
|head=予定世代、manifest不一致|recovery_required、書込停止|
|headが第三の世代|競合隔離、上書き禁止|
|作業DBに同一operation結果あり|結果復元、再実行禁止|
|下流観測不能|recovery_required、再実行禁止|
外部副作用を伴う後続機能は別journal。上表をEDAのexactly-once保証に転用しない。
## 5. 型境界
候補正本10 kindの参照はproject/snapshot/profile/kind/revisionをCoreで検証。派生型を汎用書込で受け付けない。SQLite FKだけではkind一致を保証しないため、候補DDLでは型別参照の複合キーまたはtriggerを比較検討。revisionはM2候補の1..9007199254740991、変換前に整数検査。巨大件数は十進文字列、丸め禁止。旧v1への遡及変更なし。
## 6. 読取・GUI
head世代と索引世代を別表示。索引未反映の0件を対象なしと扱わない。選択tokenとsnapshot/profileが一致する応答のみ採用。既存左右比較・関連線・AI右/下ドックを維持。UI刷新なし。競合時は最新差分と再previewを提示し無断上書きしない。
## 7. 固定受入候補
PUB-01 同一再送、02 異digest、03 別actor、04 認可失効、05 正本/探索同一ID競合、06 予約直後停止、07 intent直後停止、08 候補破損、09 head切替直後停止、10 索引失敗、11 第三head、12 作業DB結果のみ、13 下流観測不能、14 旧epoch、15 型不一致、16 profile不一致、17 safe integer超過、18 派生型書込、19 古い選択応答、20 tombstone再利用拒否。全件未実行。正式DDL・HTTP応答型・OS耐久性・独立レビューは未決。既存MVP優先順位を変更しない。
