# 82 検証項目の重複・同値判定 v0.15

## 1. 範囲
P0。14/24/26/35/36を補完。M2手動、M3決定論的探索、M4 AIを維持。既存MVPを拡張しない。

## 2. 機能要求
正規化した条件、刺激、時点、期待、観測、profile、資源関係を比較。完全一致、同値候補、包含候補、部分重複、別項目、unknownを区別。

## 3. 処理契約
構文一致を先に処理、型付き式はsolverで差集合を評価。自然言語類似は候補検索のみ。統合は承認付き、元IDと証跡保持。
Task/WorkItemの既存契約を再利用。入力snapshot/profile、対象キー、入力digest、モデル・prompt版、試行、出力参照、診断を保存。候補と承認、処理完了と要求充足を分離。

## 4. Workbench
対象一覧、未処理、候補、blocked、failed、staleを表示。原文と候補を左右比較し、根拠へジャンプ。予算停止はpartial。承認なしに正本変更しない。

## 5. 受入
- AI-82-01: 同時動作の対称交換と順序逆転を区別。刺激同一でも異なるcheckpointは削除しない。
- AI-82-02: 中断・再開で対象消失なし。
- AI-82-03: 根拠不存在・版不一致を拒否。
- AI-82-04: AI候補を自動承認しない。

## 6. 未決事項
正式schema/API、adapter、実fixture、評価測定は未実施。初稿。

## 7. 同値・包含判定詳細（v0.20）
### 7.1 正規化
PatternSignature {profileId,scopeRef,preconditionRefs,stimulusSequence,temporalRelations,resourceRelations,expectedChecks,obligationRefs,semanticVersion}。IDではなく型、条件、値、観測点、時点、量化範囲を比較。順序依存配列は並べ替え禁止。対称同edge関係のみ34の正規化を適用。自然言語の空白正規化は検索用であり意味同値を保証しない。
### 7.2 判定段階
(1) 完全一致hash検索、(2) scope/profile/観測点/時点で候補絞込、(3) 91の条件差集合評価、(4) 刺激順序・資源関係・checkpointの対応確認、(5) 独立レビュー。
EquivalenceCandidate {leftId,rightId,classification,scopeDigest,matchedCheckpointPairs,unmatchedLeft,unmatchedRight,solverResultRefs,rationale}。classification=exact/equivalence_candidate/left_included/right_included/partial_overlap/distinct/unknown。
条件P⊆QのUNSATだけでパタンの包含とはしない。刺激が同じでも期待や観測が欠ければpartial_overlap。異なる時点・構成、非対応式、到達性仮定差はunknownまたは別項目。包含判定方向は表示する。
### 7.3 統合
MergeProposalにsurvivor、元ID、義務/期待対応、旧証跡、影響リンクを保持。承認前は元パタン維持。承認後も元IDは履歴とaliasとして保存し、旧実行結果を新期待へ自動移行しない。削除ではなく置換関係を記録。
### 7.4 受入追加
EQ-D01 対称同edgeと逆順beforeを区別。EQ-D02 同刺激・別期待は統合不可。EQ-D03 包含方向反転を検出。EQ-D04 異profile別判定。EQ-D05 solver timeoutでunknown。EQ-D06 統合後の元ID・旧証跡保持。

## v0.33 パタン削減・検出能力
[詳細契約](verification-pattern-reduction-contract.md)。義務対応を保持する削減、故障注入、品質指標を追加。参照計算5件照合済み、Node runner全体と意味試験24件は未実行。正式統合未済。

## v0.34 IP別Oracle
[詳細契約](ip-independent-oracle-contract.md)。5 IP原文照合、33シナリオ候補。実行・独立gold承認・正式統合未済。
