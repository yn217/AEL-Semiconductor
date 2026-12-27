# Oracleイベント実行契約 v0.35（候補）
## 1. 範囲
同期FIFO default 32×8を先行対象とする。既存24行oracleと33シナリオを維持。固定系列は独立承認前の候補。
## 2. 入力
fixtureId,sourceCommit,profile,cases。caseはid,events。eventはedge,domain,inputs,expectedSample,expectedPost。edgeは0始まり連続、先頭reset必須。入力はpre安定、sample受付、post NBA後。32bitデータは非負整数。X/Z対象外。期待値とDUT観測を別管理。
## 3. 実行
reset優先。受付はpre queue長で独立判定。readはpre head、writeは末尾。pointerは受理数mod8。非受理readはrd_data保持。resetは論理queue廃棄、物理memory clear不要。期待値にDUT受付を流用しない。
## 4. 複数domain候補
timeTickは非負正規10進文字列、単位をmanifest固定。同tick全domainのpreを取得し評価後一括commit。同domain同tick重複禁止。非同期resetは別event。時刻不明を同時とみなさない。
## 5. 結果候補
runId,vectorDigest,sourceDigest,profileDigest,oracleVersion,adapterVersion,checkpoints。checkpointはeventRef,phase,observable,requirementRefs,expected,actual,status,reason。欠落観測unknown、未実行not_run、旧版stale。必須FAILありfail、全必須PASSならpass、その他incomplete。環境違反別軸。
## 6. 固定系列
FIFO-SEQ-01はreset、empty同時要求、中間同時要求、drain、empty拒否の5edge。参照計算で35期待値一致。Full、wrap、reset中の残留データ、memory非更新は次の固定系列・構造検査で追加する。正式JSON Schema、結果schema、runner、実RTL、独立レビューは未完了。

## 7. v0.36 固定系列と型契約
SEQ-02はreset→8 write→full write拒否→full同時read/write→再充填→8 read→最大32bit値write→残留データreset→empty read。両pointer wrapとデータ順序を観測。REQ-FIFO-001〜008に対応する候補だが全義務充足ではない。特にmemory非更新の直接観測、full/empty出力、edge間reset受付抑止は未収録。
候補schemaはschemas/fifo-oracle-vector-candidate.schema.json。全field必須、追加field禁止、bitは整数0/1、dataはuint32、pointer 0..7、occupancy 0..8。case ID重複、edge連続、先頭resetは意味検査。event参照はcase IDとedgeの組。sourceCommitは原文版を維持する。要求IDのcheckpoint単位対応と結果schemaは後続。
参照計算28 edge、196期待値一致。合成参照モデル変異full_bypassとwrap_missingの差異検出。実RTL変異ではない。Node runner登録済みだがrunner自体とJSON Schema validatorは未実行。独立レビュー未実施。

## v0.37 非同期FIFO
[詳細契約](async-fifo-event-oracle-contract.md)。複数domain同tick評価、条件付きready/flag、reset別event、固定2系列。flag正当性・物理証跡は別検査。
