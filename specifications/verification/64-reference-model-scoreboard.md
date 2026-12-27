# 64 Reference Model・Scoreboard v0.13

## 1. 適用範囲
P1。既存09,38,51の詳細化。MVPは既存11の手動登録・閲覧・リンクを維持し、自動解析・外部実行は後続。既存19のschema v1を無断変更しない。

## 2. データ契約
拡張型候補: ReferenceModel, ComparisonPolicy, ExpectedTransaction, MatchResult。stable ID、snapshot/profile、instance、原文anchor、artifact digest、取得元、承認状態を保持。定義・候補・実行証跡を別管理。取得不能とゼロを区別。

## 3. 機能要求
モデル版、入力、状態、数値精度、許容誤差、ID matching、ordering、timeout、reset flushを定義。DUT由来の期待値と独立モデルを区別。未照合、余分、欠落、重複、誤値を別分類。

## 4. 処理・整合性
入力を版固定し、型・参照・適用構成・証跡の整合性を検査する。未対応のtool属性は原データを保持しunknownとする。09のRequirement→Acceptance→Obligation→Pattern→Checkpoint→Evidenceを維持。リンク存在だけで検証済みにしない。変更影響は10に従いstale化し、過去結果を保持する。

## 5. ブラウザWorkbench
仕様式、モデルコード、scoreboard、期待/実測transactionを左右比較。 選択ID、snapshot、profileを共通Viewerで同期。戻る操作で選択とscrollを復元。発光なし、色と文字の併用、欠落根拠を明示。

## 6. API・CLI・MCP
20のsnapshot付き読み取りと診断契約を再利用。拡張endpoint/schemaは実装前レビューで確定。外部tool実行は自動承認しない。AI推定は候補として保持。

## 7. 評価・受入
同ID順序違反、異ID合法逆順、余分応答、終了時未照合を検出。モデルとRTLの同一誤りは独立性リスクとして表示。
- V64-AT-01: 上記fixtureの期待結果を独立oracleで確認。
- V64-AT-02: 欠落・不一致・不明状態を区別。
- V64-AT-03: 原文、コード、検証証跡へ双方向移動。
- V64-AT-04: 異snapshot/profileの証跡を混用しない。
- V64-AT-05: 未実行・DEMOを実績に含めない。

## 8. 未決事項
正式schema/API、adapter実装、fixture実ファイル、性能測定、実ブラウザ試験は未実施。本書は初稿。

## 9. 詳細実装契約 v0.23（レビュー案）
### 9.1 型
ReferenceModel {id,versionDigest,implementationArtifactRef,sourceAnchorRefs,inputContract,outputContract,stateContract,independenceNotes}。ComparisonPolicy {identityScope,matchingRule,orderingRule,fieldRules,timeoutRule,resetRule}。FieldRule {fieldRef,metric,limit?,zeroReferencePolicy?,specialValuePolicy?}。ExpectedTransaction {key,epoch,acceptOrder,expectedFields,sourceRefs}。MatchResult {expectedRef?,actualRef?,classification,fieldMismatches,timeEvidence}。
### 9.2 照合
仕様と承認済み入力から期待を生成し、DUT出力を期待にコピーしない。受付イベントで期待集合に登録。51のID scope/epoch/順序に従って応答を一意に照合。候補複数で任意選択しない。誤値、順序、余分、重複、未照合、欠落を区別。timeoutまたは終了条件到達までは未照合を欠落確定にしない。reset flushは仕様に従い、旧epoch応答を新transactionに対応させない。数値誤差は38のmetricと許容範囲を使用。NaN等は明示規約のみ。
### 9.3 独立性とGUI
参照モデルの実装共有/RTL依存を記録し同一誤りリスクを提示。モデル版変更で旧証跡stale。期待生成式、monitor、scoreboard比較、expected/actual transactionを相互参照。モデル自動実行は後続の許可runnerのみ。
共通のID・snapshot/profile・原文根拠は19/89に従う。正式拡張型と外部adapterは別契約レビュー。MVPの手動登録・閲覧・リンク範囲を維持。
### 9.5 詳細受入（未実行）
- SB-D01: 仮同ID順序保証で逆順違反。
- SB-D02: 仮異ID順序自由で逆順合法。
- SB-D03: 余分/重複応答を分離。
- SB-D04: 終了時未照合を欠落候補。
- SB-D05: reset後epoch違いを誤照合しない。
- SB-D06: DUT由来期待は独立oracleとしない。
