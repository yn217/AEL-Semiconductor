# v0.99f 契約試験自動実行ハーネス・CI統合（候補）

[v0.99e](../../docs/contract-test-execution-evidence.md)を具体化する。既存20 runnerの基準blobを全件照合し、直接参照する入力33辺を基準treeのblobに対応させた。[実行計画候補](../../tests/readiness/contract-runner-plan-v099f.json)。間接import、動的読取、環境依存は未確定。今回runnerは未実行。正式契約・CI設定・製品コードは変更しない。

## 1. 構成
Planner → Preflight → Scheduler → isolated Worker → Evidence Collector → Independent Validator → Publisher → Read Model。Plannerは要求・受入・case・runner・入力・環境の版を固定する。Workerは判定権限を持たず、実測を返す。Validatorは事前固定oracleと比較し、Publisherは証拠整合性とleaseを検査する。CIの成功と製品受入を分離する。

## 2. 実行計画と依存
PlanIdはbaseline、選択runner集合、入力manifest、環境、oracle、実行ポリシーの正規化digestに結び付ける。依存辺は data、tool、prerequisite、resource の別。ファイル依存をrunner実行順に誤変換しない。既存20本に明示的runner間依存は今回設定しない。実行前に閉包を検証し、不明ならblockedまたは調査専用実行（正式受入不可）。循環、欠損、重複ID、未知実行形式を拒否。
順序は全体preflight、形式検査、参照計算・隔離DB試験、証拠検査、集約。独立試験は並列可。形式検査失敗で無関係な試験まで成功扱い/停止扱いにしない。依存失敗の下流のみblocked。初期候補は2 worker、120秒/runner、上限超過はtimeout。実測で変更し、設定digestを保存する。

## 3. Workerと復旧
queued→leased→running→collecting→validated→published。blocked/error/timeout/cancelledは別終了理由。leaseEpochをCAS更新し、旧workerの結果を採用しない。各attemptに専用checkoutまたは読取専用入力と専用temp、DB、ログを割当てる。worktreeだけをセキュリティ境界としない。shell=false、argv許可リスト、Python最適化無効（assert消失防止）、NODE_OPTIONS等の環境注入を制御。stdout/stderrは別保存、上限到達はtruncatedとして証拠不完全。Windows Job Object等とLinux process group等で子process停止を検証する。停止未確認のworkerを再利用しない。
再起動時は確定manifestとattemptを照合し、未公開結果は再検査。外部副作用が不明なら自動再実行しない。再試行は別attempt、旧ログ保存。cancelとpublish競合はCASで決着。公開済み結果は再送で重複登録しない。

## 4. 独立判定
既存runnerはlegacy_process_onlyとして扱う。個別IDを出力するものも、完全な期待値/実測値/予定集合を保証する共通protocolは未確認。exit 0はprocess成功のみ。将来のJSONL候補は header(planId,attemptId,expectedCaseSetDigest)、case(caseId,expectedRef,actualRef,verdict)、footer(observedCaseSetDigest,count)。欠落、重複、未知ID、footer後出力、hash不一致を拒否。runner自己申告PASSを独立validatorのPASSに置換しない。固定oracleの変更は別レビュー。

## 5. CI・OS
PRは固定headとbaseを記録し、静的検査と候補回帰を実行。mainは全候補runnerを対象とする案。Windows 10実機とLinuxの証拠を別管理し、CI Windows ServerをWindows 10の代替合格にしない。Python/Node/SQLite/jsonschema版、依存lock、OS build、locale、timezone、改行、path caseを保存。未導入依存はblocked。依存取得は明示許可された準備工程のみ。PR由来コードに秘密情報や書込tokenを渡さない。外部CIへの機密RTL/ログ送信は既定禁止。CI workflowの実装と利用環境は別途承認。
回帰選択は旧新の依存グラフの和、削除/追加、zero-hit依存、oracle変更、環境変更を含む。閉包不明なら全対象へ拡張。選択外はnot_selectedでありPASSではない。キャッシュは完全な入力/環境/runner/oracle/policy一致と証拠再検査が必要。

## 6. Workbench取込
manifestとartifactをstagingで検査し、同一snapshotに公開。実行履歴、未実行、blocked、FAIL、旧版、証拠不足を独立表示。要求→受入→case→attempt→ログへ移動。既存関連線、左右/上下比較、AI右/下ドックを維持。AIは説明候補のみ。正式受入への昇格はv0.99eとG0〜G7を満たす別操作。

## 7. 受入候補
|ID|対照|期待|
|---|---|---|
|HC-01|入力blob不一致|preflight拒否|
|HC-02|依存閉包不明|正式受入blocked|
|HC-03|循環依存|計画拒否|
|HC-04|独立runner失敗|無関係runner継続|
|HC-05|共有DB競合|隔離または直列化|
|HC-06|旧lease結果|採用拒否|
|HC-07|timeout子process残存|隔離・復旧要求|
|HC-08|ログ上限超過|証拠不完全|
|HC-09|exit 0・case欠落|個別受入unknown|
|HC-10|Python -O|実行拒否|
|HC-11|oracle変更|旧結果stale|
|HC-12|削除された依存辺|旧新和で再試験|
|HC-13|未知依存|全対象回帰|
|HC-14|Linuxのみ成功|Windows未実行|
|HC-15|PRから秘密参照|拒否|
|HC-16|再起動・公開済みattempt|重複なし|
|HC-17|cancel/publish競合|単一確定結果|
|HC-18|全候補runner成功|製品ゲート未達維持|

18件未実行。次工程は直接依存の再帰確認、実行ハーネスの限定試作、隔離実行の生ログとcase対応。既存REMとG0〜G7判定を維持する。
