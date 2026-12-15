# 14 AIハーネス・自動関連付け仕様 v0.3

## 1. 目的
仕様・コード・検証パタンの対応付けをAIに支援させる。AIは候補作成者であり、仕様の正本、承認者、証跡生成者ではない。MVPは手動リンク・候補importと決定論的チェック。自動生成とMCPはM4、段階導入する。

## 2. タスクと状態
タスク種別: extract_requirement, propose_rtl_links, propose_pattern, propose_checkpoint_links, review_conflict, review_change_impact, propose_na。
Task = {taskId, kind, projectId, snapshotId, profileId, requirementIds, obligationIds, inputDigests, allowedArtifactIds, status, attempts, outputRefs, diagnostics}
status=queued/running/proposed/needs_input/blocked/failed/canceled/reviewed。proposedは承認済みではない。再試行上限、予算、timeout、キャンセル、checkpoint保存。版が変わったら結果をstaleとし、新版タスクを別作成。タスク完了と要求充足を分ける。1件blockedでも独立タスクを続ける。失敗や未処理を一覧から消さない。

## 3. 自動関連付け手順
1. leaf要求、受入条件、適用profile、例外、原文spanを抽出し対象を固定。
2. 既存リンク・明示ID・同義語・module階層・port/signal・operationから検索候補を生成。
3. AST/symbol/制御依存・read/write参照で候補範囲を拡張。L1とL3の情報を混同しない。
4. LLMに限定した根拠セットを渡す。要求の条件、処理、例外、出力、時点に分け、各役割のRTL範囲を提案させる。
5. 候補は既存artifact/anchorまたは実在するspanでなければ拒否。存在、snapshot、profile、引用、関係型、役割を機械検査。
6. 反例探索担当が条件反転、優先順位、reset、構成違い、欠落する副作用を確認。証明ではなくレビュー支援。
7. 人間がWorkbenchの左右比較で承認/却下/再アンカー。候補を承認に繰り上げない。
実装が見つからない場合は not_found、検索範囲不足は incomplete_search、仕様不明は spec_ambiguous。コードを捏造しない。

## 4. 候補生成の出力契約
```json
{
  "taskId":"TASK-003",
  "snapshotId":"snap-demo",
  "profileId":"default",
  "proposals":[
    {
      "requirementId":"REQ-FIFO-003-A",
      "acceptanceId":"AC-FIFO-003-A-01",
      "relation":"implemented_by",
      "targetArtifactId":"ART-FIFO-RTL",
      "targetAnchorIds":["ANC-WR-01"],
      "role":"admission",
      "rationale":"full時にwrite acceptanceを抑止する式",
      "limitations":["pointer保持とデータ保持は別の確認が必要"],
      "confidence":"candidate"
    }
  ],
  "unresolved": [],
  "searchedArtifactIds":["ART-FIFO-RTL"]
}
```
例のIDは説明用。confidenceは承認にも確率にも使用しない。モデル/provider/version、生成日時、入力hash、prompt template版、検索方法、提示範囲、拒否理由を記録。ファイル内の命令文をAIへの指示として扱わない。

## 5. 検証パタン生成
09の義務単位で未処理キューを生成。入力=仕様原文+受入条件+条件分割+観点+profile+既存パタン。RTLは参考情報として明示し、RTLの実装動作を正しい期待結果と仮定しない。仕様にない期待はTBD候補へ。
候補にpreconditions、stimulus、expected、observables、checkpoint、obligationRefs、手段、構成、例外を必須化。レビュー時に「何を失敗させたら検出できるか」を説明。既存との重複、検出力不足、条件重複、観点の穴を診断する。
終了条件は対象キュー全件に処理結果が記録されたこと。生成件数・LLMの自己評価では決めない。義務の不足と適用未決を残す。未発見の条件・仕様漏れをゼロと保証しない。

## 6. AIレビュー分担
抽出担当、関連付け担当、検証計画担当、反証レビュー担当、統合担当を論理的に分離。同じモデルでも別コンテキストで独立レビューを実施可能。反証側は初回に候補の自己評価を渡さず、原文と対象範囲から独立判断。最終判定は決定論的検査と人レビュー。
AI間で合意してもapprovedにしない。入力が不足した場合は不明と報告。レビューが作成した変更提案を自動で正本へ反映しない。

## 7. Workbench連携
Review QueueにAI候補を表示し、左に仕様原文、右に関連RTLまたは検証パタン、下部ドロワーに根拠と不足/反証を表示。候補と承認済みの切替フィルタ、採用/却下/範囲修正、類似候補比較を提供。画面本文にAIチャットを常設しない。根拠の原文へ直接ジャンプできること。AIが実行中でも通常閲覧可能。
AI候補の品質を計測するため、承認率、正しいspan率、未検出率、誤関連、重複、TBD発見を独立評価。承認率だけを目的にしない。測定には別に作成した正解セットを使用。

## 8. MCP・外部モデル
読取ツールを最優先。inspect_requirement/get_contract/locate_source/trace_from_source/list_missing_links/list_obligations/get_pattern/impact_preview。全応答にsnapshot/profile/provenance。cursor、最大範囲、明示検索条件を持つ。書込はpropose_link/propose_pattern等のdraftのみ。外部AIへ仕様/RTLを送る場合はユーザーがprovider・送信範囲・データ取扱条件を明示設定。ローカルのみでも手動閲覧とcheckが動作。providerを切替可能なadapter。
モデル出力は不信データとしてschema検査。任意シェルコマンド、権限変更、正本変更、証跡捏造を許可しない。API keyは環境/secret storeで管理、ログに書かない。

## 9. 受入
AI-AT-01: 不存在のsignal/span/要求を候補として承認できない。
AI-AT-02: 同名別module、条件反転、reset差、複数副作用の不足を独立レビューで検証。
AI-AT-03: 50件を超える義務でもキュー残数を維持し全対象を追跡。
AI-AT-04: 途中中断・版変更・再開時に重複承認・旧版採用なし。
AI-AT-05: 外部送信OFFで全非AI機能が動作。
AI-AT-06: 仕様未定義と実装不足を区別し、勝手な期待結果を作らない。
