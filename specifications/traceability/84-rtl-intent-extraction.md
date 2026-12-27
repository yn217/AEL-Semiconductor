# 84 RTLからの仕様候補抽出 v0.15

## 1. 範囲
P1。14/24/26/35/36を補完。M2手動、M3決定論的探索、M4 AIを維持。既存MVPを拡張しない。

## 2. 機能要求
SV解析の階層、条件式、状態更新、出力、保持、reset、parameterを根拠に実装由来候補を生成。仕様意図と分離し、実装を正解oracleにしない。

## 3. 処理契約
抽出→原文対応検索→一致/差異/仕様未確認→レビュー。未elaborated構成やblackboxを明示。
Task/WorkItemの既存契約を再利用。入力snapshot/profile、対象キー、入力digest、モデル・prompt版、試行、出力参照、診断を保存。候補と承認、処理完了と要求充足を分離。

## 4. Workbench
対象一覧、未処理、候補、blocked、failed、staleを表示。原文と候補を左右比較し、根拠へジャンプ。予算停止はpartial。承認なしに正本変更しない。

## 5. 受入
- AI-84-01: 受付条件反転のRTLから誤った仕様を自動採用しない。
- AI-84-02: 中断・再開で対象消失なし。
- AI-84-03: 根拠不存在・版不一致を拒否。
- AI-84-04: AI候補を自動承認しない。

## 6. 未決事項
正式schema/API、adapter、実fixture、評価測定は未実施。初稿。

## 7. 実装由来候補抽出詳細（v0.20）
### 7.1 入力と粒度
ExtractionTarget {snapshotId,profileId,instanceRef,processRef?,symbolRefs,parseLevel,coveredScope}。89/92のElaborated IRを優先。L1では構文からの候補に限定し、instance/幅を推測しない。blackbox、暗号化、未展開generate、dynamic callを対象範囲に明示。
ImplementedBehaviorCandidate {id,origin=rtl_observation,guardRefs,readRefs,writeRefs,effectRefs,timing,sourceSpans,parseQuality,limitations,matchedRequirementRefs}。
### 7.2 抽出
受付条件、状態更新、保持、出力、副作用、reset、エラー分岐、parameter依存を抽出。always_ffのNBAとcombを分離。guardを合成する場合は前提・優先順・分岐元spanを保持し、評価不能はunknown。read/write依存だけから実際の動的伝搬やプロトコル意図を断定しない。
仕様との比較結果はmatches_candidate/diff_candidate/no_spec_found/incomplete_search/unknown。仕様期待との比較は承認済み根拠のみ。差異は仕様不足・RTL不具合・解釈差の候補として出し、人が分類。仕様への採用は79のdesign_proposalとして別操作。
### 7.3 受入追加
RTL-D01 !full→full反転で差異候補、仕様不変。RTL-D02 NBAとcombの時点区別。RTL-D03 同module異幅instance。RTL-D04 blackboxを完全抽出扱いしない。RTL-D05 未記述期待の自動採用禁止。RTL-D06 原文spanと条件の逆引き。
