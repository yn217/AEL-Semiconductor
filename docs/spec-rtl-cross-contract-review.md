# STR-09 既存仕様との整合レビュー・採否台帳（候補）
対象は02/03/07/10/13、M2共通受付公開契約、STR-01/08の取得済み条項。全仕様逐条監査ではない。正式契約を優先し、以下の採否案は未承認。
## 1 差分台帳
|ID|既存根拠|STRとの差分|採否案・次工程|
|---|---|---|---|
|C01|03 UI-010、07 選択順、10 §6|複数候補の自動移動と非選択|承認済み解決済み直接リンクのみ安定順で自動移動。未承認候補は非選択。pin優先。STR-15|
|C02|10 §3|全span必須とSTR-01 OR代替|既存trace内は全span AND。ORは別候補束の派生表示のみ。正式schema変更まで充足判定に使わない。STR-10|
|C03|02 ID、13 nodeId|atom/fragment IDの寿命|snapshot内IDと永続anchor/traceを別型。再解析時に旧IDを無断再利用しない。STR-10|
|C04|02/13 原文位置|byte spanと行列|原文byte半開、1-based code point、Monaco UTF-16変換。CRLF/BOM保持。STR-13|
|C05|13 解析段階|STR-03依存索引のMVP範囲|MVP L1必須、L2利用可能範囲のみ。L3/UVMはM3。未解析を完全扱いしない。STR-16|
|C06|02 必須リンク充足率|STR-01 atom分母|要求単位の既存指標を変更せずatom関連率を別指標。適用未決/NA/空分母明示。STR-10|
|C07|10 §5|STR-05 task/finding状態|taskとfindingは作業状態。trace proposed/approved/rejected/staleを再定義しない。保留は作業状態。STR-10|
|C08|10 §1/3|STR-06位置更新|一意・意味・適用条件・依存同一の位置更新のみ。新承認を自動生成しない。STR-12|
|C09|02 正本|STR-08 DB transaction|承認正本は既存ファイル世代。SQLiteは索引または作業状態。SQL commitのみで承認成功としない。STR-12|
|C10|M2 v0.94 共通受付|STR-08 idempotencyKey|新規独立registryを作らずproject/requestIdとoperationIdの候補契約へ整合。正式採用前は別案。STR-11|
|C11|M2 v0.94 公開復旧|STR-08 index pointer|正本headと索引世代を区別。head CAS後の索引失敗はindex_pending、再承認しない。STR-12|
|C12|03 P0性能|STR-08 p95通常操作1.5秒|1.5秒は初期操作可能表示。150ms cached選択、500ms uncached 10k行。一般操作全体に拡張しない。STR-16|
|C13|02 EvidenceRun|STR-07評価|benchmark結果は製品検証証跡と別。合成データDEMO、実行なしPASS禁止。STR-13|
|C14|10 §4|STR-06影響探索|旧新graph unionは追加候補。未解析/打切りで影響なし禁止。STR-12|
|C15|07 selection|STR-08非同期処理|token/snapshot/profile一致にindexDigestを追加する候補。旧応答破棄、pin保持。STR-15|
## 2 優先順位
既存READMEの優先規則（19とschemasを旧例より優先、画面07、検証09、MVP11）を維持。STR文書は候補であり単独でMUSTを上書きしない。矛盾時は既存正式契約に従い、候補機能を未対応表示。M2正式化候補も承認済みと扱わない。
## 3 固定対照ケース案
R09-01 approved A/Bとcandidate C→Aへ安定順移動、全件表示。02 candidateのみ→移動なし。03 pin→置換なし。04 AND span欠落→partial。05 OR候補のみ→既存充足率不変。06 同名別profile→別参照。07 CRLF/日本語/絵文字→原文byteとUTF16可逆。08 L1→L3表示禁止。09 applicable要求2、完全1→50%、atom率別。10 AI finding accepted_as_note→trace承認なし。11 コメント移動一意→承認履歴維持。12 guard変更→stale。13 head公開前停止→成功なし。14 head公開後索引失敗→index_pending。15 同requestId異digest→競合（M2候補）。16 旧token応答→破棄。17 benchmark合成PASS→実証跡集計外。18 探索打切り→影響不明。全件未実行。
## 4 採用ゲート
各C IDにowner、決定、根拠blob、変更対象、受入ID、承認者を付与。STR-10〜12は候補ファイルを分離し既存schema/API/DDLを上書きしない。正式移行は全差分の承認、互換性試験、移行/rollback、独立レビュー後。今回の15件は限定レビューであり未読条項、STR-02〜07全節、実装との照合、既存候補間の完全突合は残る。
