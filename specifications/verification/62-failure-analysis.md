# 62 FAIL原因解析 v0.13

## 1. 適用範囲
P0。既存09,10,61の詳細化。MVPは既存11の手動登録・閲覧・リンクを維持し、自動解析・外部実行は後続。既存19のschema v1を無断変更しない。

## 2. データ契約
拡張型候補: FailureEvent, Mismatch, CausalCandidate, DebugSession。stable ID、snapshot/profile、instance、原文anchor、artifact digest、取得元、承認状態を保持。定義・候補・実行証跡を別管理。取得不能とゼロを区別。

## 3. 機能要求
最初に観測された不一致と根本原因を分離。run、checkpoint、expected/actual、時刻、instance、log span、波形参照を保存。時系列と依存から候補を生成し、因果確定には証拠とレビューを要求。

## 4. 処理・整合性
入力を版固定し、型・参照・適用構成・証跡の整合性を検査する。未対応のtool属性は原データを保持しunknownとする。09のRequirement→Acceptance→Obligation→Pattern→Checkpoint→Evidenceを維持。リンク存在だけで検証済みにしない。変更影響は10に従いstale化し、過去結果を保持する。

## 5. ブラウザWorkbench
左に失敗要求と期待値、右にchecker/RTL、下に前後波形。候補の根拠、反証、未取得データを表示。 選択ID、snapshot、profileを共通Viewerで同期。戻る操作で選択とscrollを復元。発光なし、色と文字の併用、欠落根拠を明示。

## 6. API・CLI・MCP
20のsnapshot付き読み取りと診断契約を再利用。拡張endpoint/schemaは実装前レビューで確定。外部tool実行は自動承認しない。AI推定は候補として保持。

## 7. 評価・受入
pointer不一致が先に観測され後でscoreboard failするfixtureで両者を保持。ログ欠落時に根本原因を捏造しない。
- V62-AT-01: 上記fixtureの期待結果を独立oracleで確認。
- V62-AT-02: 欠落・不一致・不明状態を区別。
- V62-AT-03: 原文、コード、検証証跡へ双方向移動。
- V62-AT-04: 異snapshot/profileの証跡を混用しない。
- V62-AT-05: 未実行・DEMOを実績に含めない。

## 8. 未決事項
正式schema/API、adapter実装、fixture実ファイル、性能測定、実ブラウザ試験は未実施。本書は初稿。

## 9. 詳細実装契約 v0.23（レビュー案）
### 9.1 データ
FailureEvent {runId,checkpointRef,instanceRef,eventTime?,expected,actual,logAnchorRefs,waveRefs,classification}。CausalCandidate {failureRef,upstreamRefs,dependencyPaths,observedMismatchRefs,hypothesis,counterEvidenceRefs,missingEvidenceRefs,reviewState}。DebugSession {id,snapshotId,profileId,runId,selectedFailureRef,investigationHistory}。
### 9.2 解析手順
1 manifestと鮮度検査。2 checkpointから期待/観測/時点を復元。3 同runの先行不一致と時間関係を取得。4 75の構造依存を上流へ探索。5 波形/ログで実際の値と時点を照合。6 原因候補と反証を生成。7 人が原因分類（RTL、検証環境、仕様曖昧、構成、infra、未確定）を確認。時間的先行だけで因果を確定しない。欠落波形はmissingEvidence。再現実行は63の明示操作。
### 9.3 表示
最初の観測不一致、報告されたFAIL、原因候補を別列。原文とchecker/RTLを左右比較し、下部波形の前後範囲を同期。根拠不足の候補を確定表示しない。元runのFAILは修正後も履歴に残す。
共通のID・snapshot/profile・原文根拠は19/89に従う。正式拡張型と外部adapterは別契約レビュー。MVPの手動登録・閲覧・リンク範囲を維持。
### 9.5 詳細受入（未実行）
- DBG-D01: pointer不一致と後続scoreboard FAIL両方保持。
- DBG-D02: 先行時刻だけで原因確定しない。
- DBG-D03: ログ欠落はmissingEvidence。
- DBG-D04: 異runの波形を混ぜない。
- DBG-D05: checker誤りの候補も保持。
- DBG-D06: 修正後PASSで元FAILを消さない。
