# 79 AI仕様書作成ハーネス v0.15

## 1. 範囲
P0。14/24/26/35/36を補完。M2手動、M3決定論的探索、M4 AIを維持。既存MVPを拡張しない。

## 2. 機能要求
入力資料をSourceUnitに分割し、章・要求・条件・期待・例外・保持・時間・構成の棚卸しを作成。章ごとのdraftを生成し、原文根拠と未決事項を付与。仕様のない期待を創作せずTBD。

## 3. 処理契約
章単位の生成→構造検査→独立レビュー→差分承認。章間参照と用語辞書を版固定。
Task/WorkItemの既存契約を再利用。入力snapshot/profile、対象キー、入力digest、モデル・prompt版、試行、出力参照、診断を保存。候補と承認、処理完了と要求充足を分離。

## 4. Workbench
対象一覧、未処理、候補、blocked、failed、staleを表示。原文と候補を左右比較し、根拠へジャンプ。予算停止はpartial。承認なしに正本変更しない。

## 5. 受入
- AI-79-01: 未取得の表と脚注がある場合、全章完了にしない。
- AI-79-02: 中断・再開で対象消失なし。
- AI-79-03: 根拠不存在・版不一致を拒否。
- AI-79-04: AI候補を自動承認しない。

## 6. 未決事項
正式schema/API、adapter、実fixture、評価測定は未実施。初稿。

## 7. 仕様作成処理の詳細（v0.20）
### 7.1 入力・出力
AuthoringPlan {id, revision, snapshotId, profileId, componentRef, sourceManifestRef, chapterTemplateVersion, terminologyDigest, taskRefs}。
ChapterDraft {id, chapterKey, baseArtifactRef?, baseDigest?, sections[], requirementCandidates[], decisions[], unresolvedRefs[], sourceUnitRefs[], reviewState}。RequirementCandidateは規範文、主体、適用条件、trigger、期待、副作用、保持、例外、時点、受入条件、原文参照を持つ。SourceUnitの引用を伴う既存仕様抽出と、新規設計提案（origin=design_proposal）を分ける。後者は根拠資料がない値を確定しない。
DecisionItem {id,question, alternatives[], affectedRequirementRefs[], affectedCaseRefs[], status, rationale?, decisionActor?}。status=open/proposed/decided/deferred。設計者の判断なしにdecidedへ遷移しない。
### 7.2 章テンプレート
|章キー|必須確認項目|
|---|---|
|scope|機能範囲、非対象、前提、依存IP|
|interface|信号、幅、方向、domain、protocol|
|configuration|parameter、合法範囲、構成差|
|normal|要求・受付・開始・完了・応答|
|state_resource|状態、遷移、資源割当/解放、保持|
|interaction|同時、順序、重複、優先、同一/異資源|
|reset_error|初期化、動作中介入、回復、禁止刺激|
|timing_performance|sample/post、latency、帯域、測定条件|
|verification|受入条件、観測、検証義務、未決|
対象外は明示理由付き。章が存在するだけで確認済みにしない。各章は独立タスクとし、用語と共通I/Fは共有版固定。相互参照が循環する場合も参照候補を保持し、承認待ちとして処理。
### 7.3 処理順・反証
棚卸し→章割当→用語辞書→要求候補抽出→決定事項とTBD分離→章生成→参照/型検査→80の独立レビュー→章間整合性確認→人レビュー。章の再生成で承認済み要求IDを置換しない。既存要求変更はbaseDigest付き差分。原文編集は後続67の範囲、MVPはsidecar候補のみ。
設計例: FIFO Full時のwriteを許可するかは選択肢であり、既存仕様の拒否規則を変更するなら設計判断を起票。未定義のX/ZはTBDのまま。
### 7.4 受入追加
AUT-D01 全9章の適用判断記録。AUT-D02 未取得図注で棚卸し未完。AUT-D03 新規設計値の自動確定拒否。AUT-D04 同じ原文から再生成して既存ID維持。AUT-D05 章間I/F幅矛盾の診断。AUT-D06 承認なしの原文差分適用禁止。
