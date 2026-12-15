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
