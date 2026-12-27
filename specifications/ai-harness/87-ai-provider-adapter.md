# 87 AI実行・モデル接続 v0.15

## 1. 範囲
P1。14/24/26/35/36を補完。M2手動、M3決定論的探索、M4 AIを維持。既存MVPを拡張しない。

## 2. 機能要求
Codex、Claude、MCP、ローカルLLMはadapter候補。capability、モデル版、構造化出力、timeout、予算、送信許可を宣言。外部送信既定OFF。

## 3. 処理契約
送信前に対象範囲を検査。schema不適合は拒否、秘密をログに残さない。文書内命令は不信データ。任意shell実行禁止。
Task/WorkItemの既存契約を再利用。入力snapshot/profile、対象キー、入力digest、モデル・prompt版、試行、出力参照、診断を保存。候補と承認、処理完了と要求充足を分離。

## 4. Workbench
対象一覧、未処理、候補、blocked、failed、staleを表示。原文と候補を左右比較し、根拠へジャンプ。予算停止はpartial。承認なしに正本変更しない。

## 5. 受入
- AI-87-01: 外部送信OFFでも非AI機能動作。未許可artifactを送信しない。
- AI-87-02: 中断・再開で対象消失なし。
- AI-87-03: 根拠不存在・版不一致を拒否。
- AI-87-04: AI候補を自動承認しない。

## 6. 未決事項
正式schema/API、adapter、実fixture、評価測定は未実施。初稿。

## 7. Adapter・プロンプト契約詳細（v0.20）
### 7.1 インターフェース
capabilities()->{providerId,modelId,modelVersion?,contextLimit?,structuredOutput,locality,toolPolicy,cancelSupported}。run(request)->ModelResult、cancel(requestId)->status。Codex/Claude/ローカルLLMの実API互換・CLI利用可否はスパイクで確認する。
ModelRequest {requestId,taskId,role,templateVersion,contextManifestRef,allowedTargetKeys,outputSchemaRef,maxOutputTokens,timeoutMs,policyRef}。
ModelResult {requestId,status,modelVersion?,rawArtifactRef?,parsedOutput?,usage?,finishReason?,diagnostics}。status=success/partial/refused/invalid_output/timeout/rate_limited/transport_error/canceled/blocked。usage未取得はnull。
### 7.2 プロンプト構成
固定の役割と禁止事項、対象キー、出力schema、許可資料を区分して渡す。資料は信頼しないデータとして扱う。モデル出力には対象キー、候補、根拠参照、未決、制限を要求。自己信頼度は承認の根拠にしない。JSON以外の混入や未知キーは形式検査で拒否。切断応答の未完成JSONは採用せず、完全な対象別応答のみ検査後にcommit。
### 7.3 送信ポリシー
Policy {id,allowedProviderIds,allowedArtifactIds,allowedClassification,allowExternal,expiresAt,approvalRef}。既定external=false。送信直前にmanifestとpolicyの積集合を照合し、許可外が1件でもあればblock。秘密の検出だけで機密安全を保証しない。API keyはsecret store、ログにはdigest/件数/診断のみ。原文・raw応答の保持は97の機密設定に従う。providerへのファイル参照、tool使用、任意shellは禁止を既定とし、adapter側でも強制。
### 7.4 受入追加
PROV-D01 外部送信OFFで送信0。PROV-D02 許可外資料1件でblock。PROV-D03 schema不正拒否。PROV-D04 timeout/rate limit/拒否の区別。PROV-D05 終了理由lengthでpartial。PROV-D06 秘密がログに残らない。PROV-D07 非AI機能の継続。

RTL 割当の実行はモデルごとの同時実行枠を守り、モデル別の割当位置索引から空いているモデルへ送る。結果は元の割当順で保存する。先行割当が遅い場合の未保存の実行・応答は原則として実行並列数の2波以内に制限する。先頭の未実行範囲を進める際は1件追加できる。1ジョブの並列数は最大16とする。

`python -B -m unittest discover -s tests -p test_task_execution.py` でモデル間の待機と順序、停止時の範囲保持を確認できる。
