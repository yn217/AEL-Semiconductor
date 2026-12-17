# v0.99e 契約試験の実行・証跡管理仕様（候補）

[準備ゲート](implementation-readiness-gate.md)・[横断監査](cross-contract-static-audit.md)・[引き渡し](specification-closeout-20261217.md)のG0詳細。基準 e2c9448db8dcef8f5629c131e573ba9288fac589 のtreeは非省略。tests/contracts は114ファイル、check_ runnerは20本（Node 13、Python 7）。[機械台帳](../tests/readiness/contract-runner-inventory-v099e.json)にpath、blob、起動argv、試験分類を登録。旧19本に作業DB receipt試験が追加された。今回の実行は0本。依存情報は初期候補であり完全な閉包ではない。

## 1. 試験の階層
- L0 静的参照・形式検査、L1 独立期待値と参照計算、L2 隔離DB・障害対照、L3 製品Core/API、L4 実RTL/SVA/EDA、L5 実ブラウザ・運用。階層は証拠の種類であって上位合格を推論する序列ではない。
- 候補契約の試験と正式契約の受入を別集合とする。参照計算の成功を製品PASSへ昇格しない。
- runnerの存在と受入IDの対応は別。複数受入を1 runnerで確認する場合、case単位の実際値と期待値を保存。単なる文書参照は実行証拠ではない。

## 2. 実行記録
RunManifest候補: runId, attemptId, baselineCommit, treeDigest, runnerPath, runnerBlob, inputManifestDigest, oracleDigest, environmentDigest, argv[], cwd, timeoutMs, seed, startedAt, endedAt, exitCode, terminationReason, stdoutRef, stderrRef, caseResultsRef, evidenceClass, runnerVersion, reviewRef。
InputManifestは入力・間接import・DDL・fixture・設定・実行環境の版とdigestを含む。未確定依存があればclosureStatus=incomplete。OS build、CPU arch、Python/Node/SQLite/jsonschema実版、依存lock、locale、timezoneを記録。機密環境変数の値をログに含めない。
CaseResult候補: caseId, requirementRefs[], acceptanceRefs[], expectedRef, actualRef, verdict, diagnosticRefs[], scopeRef, evidenceDigest。期待値は実行前に固定し、DUT結果から自動生成しない。

## 3. 実行手順
1. 固定commitの隔離checkoutを準備し、runner blobと入力閉包を照合。既存利用者の作業treeを変更しない。
2. 依存を固定して確認。未導入はblocked、無断のネットワーク取得は禁止。起動コマンドは台帳のargvを使用しshell展開しない。
3. runnerごとに一時作業領域、上限時間、出力量、子process管理を分離。SQLiteファイル試験は実ファイルとメモリを区別。並列時は共有DB/出力を禁止。
4. stdout/stderr、終了理由、case結果を保存。exit 0だけで合格にしない。予定case数と観測ID集合の完全一致、重複なし、全期待値一致を確認。旧runnerがcase単位の機械出力を持たない場合はprocess結果のみ保存し、個別受入は未判定。
5. artifactのhashを照合してimmutable manifestを公開。途中停止・欠落はpartialとして保存。再試行は別attemptとし失敗を上書きしない。

## 4. 判定
not_run: 未開始。blocked: 前提不足。running: 実行中。pass: 予定集合完全・期待値一致・正常終了・証跡整合。fail: 観測された期待値不一致。error: runner/環境/解析異常。timeout/cancelled: 中断。unknown: 結果不足・矛盾。staleは鮮度の別軸。承認済み対象外は理由・scope・期限・reviewを必須としPASSに加えない。
異常終了と期待値不一致が共存すればcaseのFAILは保持し、runの異常終了も保持。再実行の成功で旧失敗を削除しない。現在のsnapshot/profile/instance/入力閉包と一致しない結果は履歴のみ。

## 5. 受入集約・表示
要求→受入→case→attempt→artifactを双方向にたどる。多対多関係を重複加算しない。分母は固定された適用受入集合、適用未決と集合未確定は別表示。分母0はN/A。必須case未実行、未対応受入、期限切れ承認、証拠欠損、未解決P0があればリリース不可。G0〜G7の既存通過条件を緩和しない。
既存Workbenchの関連線、左右比較、AI右/下ドックを保持。試験結果選択で原文要求、期待値、実際値、生ログを参照。AI説明は候補であり試験結果を変更しない。

## 6. 固定受入候補
|ID|入力・操作|期待|
|---|---|---|
|TE-01|全予定case一致、証拠完全|該当階層pass|
|TE-02|exit 0だが1 case欠落|unknown、受入未完|
|TE-03|同一case ID二重出力|error、重複集計禁止|
|TE-04|期待値不一致とexit 1|case fail、根拠保持|
|TE-05|依存未導入|blocked|
|TE-06|timeout後の遅延出力|旧attemptに隔離|
|TE-07|入力blob変更|実行前拒否またはstale|
|TE-08|ログhash不一致|証拠不適格|
|TE-09|再試行でpass|旧fail保持|
|TE-10|参照runner全pass、製品未実行|製品受入未達|
|TE-11|Windows未試験、Linux pass|Windows未実行|
|TE-12|承認対象外の期限切れ|再判定必要|
|TE-13|適用集合不明|完了率unknown|
|TE-14|同一受入に複数case|必須caseすべて必要|
|TE-15|独立oracle未承認|正式受入保留|
|TE-16|未解決P0あり|正式凍結不可|

16件は仕様候補、未実行。次はrunner依存閉包・case出力形式の個別確認、隔離実行と生ログ保存、要求対応台帳へのcase単位の接続。正式Schema/API/DDL、REM、既存ゲート判定は非変更。
