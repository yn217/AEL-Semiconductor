# v0.99h 契約試験の隔離実行・証跡公開（候補）

前提: [v0.99g事前検査](contract-harness-preflight-reference.md)、[v0.99f実行計画](../../tests/readiness/contract-runner-plan-v099f.json)。既存正式契約を変更しない。

## 1. 実行許可
EXE-001 MUST: 計画の基準commit、runner集合、直接・間接入力、実行環境のdigestを固定する。動的依存が未解決の場合は調査実行のみ許可し、正式証跡への昇格は禁止。
EXE-002 MUST: runnerごとに実行ファイルと引数配列、cwd、許可環境変数、timeout、出力上限、書込先を明示する。shell文字列展開は禁止。Python最適化フラグを禁止する。
EXE-003 MUST: checkoutを読取専用とし、書込可能な一時領域をattemptごとに分離する。ネットワーク、認証情報、ユーザーhomeへのアクセスは既定拒否。OSレベル隔離が確認できない場合は正式実行を拒否する。Windows/Linuxの隔離能力は別々に認定する。

## 2. 実行状態機械
queued → preflight → authorized → running → collecting → sealed。
preflight/authorizedからblocked、runningからtimeout/cancelled/infra_errorへ遷移可能。異常終了でも取得済みログを保存する。sealedは証跡固定を意味しPASSではない。再試行は新attemptIdとし旧attemptを上書きしない。
起動直前に入力digestを再照合し、固定された実行環境で実行する。単なる事前path検査を隔離保証としない。

## 3. 資源制御
候補既定値: 1 runner 120秒、stdout/stderr合計16 MiB、同時実行2、停止猶予5秒。値は計画に記録し、超過は明示的な異常結果とする。親終了後も子processが残らないことを確認する。出力超過時は保存済みprefixと打切り理由を保持し、完全ログと表示しない。

## 4. 証跡manifest
必須: attemptId, runnerId, baselineCommit, planDigest, inputManifestDigest, environmentDigest, isolationProfileId, argv, startedAt, endedAt, durationMs, terminationReason, exitCode(nullable), stdoutDigest, stderrDigest, truncated, artifactDigests, executionStatus。
digestはSHA-256で対象bytesを照合する。manifestのdigestは自身のdigestフィールドを除外した規定canonical bytesに対して計算する。秘密を含む出力は隔離保管し、公開用のマスク済みログを別artifactとする。原本digestだけで真正性を主張しない。

## 5. 独立判定
runner終了コード、個別case実測、oracle期待値、製品受入を別レコードとする。caseId欠落・重複・未知ID・期待値版不一致は判定不能。legacy runnerのexit 0だけではcase PASSにしない。oracleはrunnerが生成した期待値を正本としない。未実行はnot_run、比較不能はinconclusive、比較不一致はfail。製品受入は既存G0〜G7のゲートを維持する。

## 6. 公開と復旧
artifactを一時領域に書き、digest照合後にmanifestをsealする。公開indexは基準世代とCASで更新する。競合時は証跡を保持して公開を保留し、旧世代の判定を現世代へ自動継承しない。途中停止時は未sealのattemptをabandonedとして回収し、成功扱いしない。原本を削除する操作は別の保持方針に従う。

## 7. 固定受入候補
| ID | 入力・故障 | 期待 |
|---|---|---|
| EXE-T01 | 間接依存未確定 | 正式実行blocked |
| EXE-T02 | checkout変更 | 起動拒否 |
| EXE-T03 | 隔離機能なし | 正式実行blocked |
| EXE-T04 | shellメタ文字を引数に含む | 展開なし |
| EXE-T05 | Python -O | 拒否 |
| EXE-T06 | timeout・子process残存 | 停止検査失敗、PASS不可 |
| EXE-T07 | 出力上限超過 | truncated=true、完全証跡不可 |
| EXE-T08 | exit 0、case結果なし | case判定不能 |
| EXE-T09 | case ID重複 | 判定不能 |
| EXE-T10 | oracle版不一致 | 判定不能 |
| EXE-T11 | 実測値不一致 | fail |
| EXE-T12 | artifact改変 | seal拒否 |
| EXE-T13 | seal前強制停止 | abandoned |
| EXE-T14 | 公開CAS競合 | 公開保留 |
| EXE-T15 | 再試行 | 新attempt、旧証跡維持 |
| EXE-T16 | 正常な参照試験 | 契約試験PASS、製品受入は別判定 |

## 8. 残作業
計画schema、依存閉包の確定、OS隔離adapter、manifest schema、独立oracle adapter、故障注入試験、CI導入。今回の16件は仕様上の受入候補であり未実行。v0.99gの単体試験および20 runnerの実行結果も今回未確認。数値は設計候補で実測根拠なし。正式凍結不可。
