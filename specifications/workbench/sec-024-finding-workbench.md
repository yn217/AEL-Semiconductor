# SEC-024 仕様指摘の統合と反証レビュー

AI タスク計画の「仕様指摘・反証レビュー」から操作する。候補の検出結果と原因確定、修正検証、閉鎖を区別する。元の仕様、RTL、検証ファイルは変更しない。

## 検出元

ローカルの graph、combination、sequence、formal の保存結果を参照する。検出元の ID と版、引用を再解決し、元の結果に結び付く引用のみを取り込む。結果の状態だけで根本原因を自動確定しない。graph は現行版との一致を確認する。

検出元の指定例を示す。ID は実行台帳から取得した値に置き換える。

* graph は kind、runId、index を指定する。
* combination は kind、runId、index、targetIndex を指定する。
* sequence は kind、runId、index、observationIndex を指定する。
* formal は kind、modelDigest、index を指定する。

指摘操作 JSON は action、findingId、expectedRevisions を持つ。新規登録では action を ingest とし、source、evidence、candidate を指定する。candidate は symptom、causeCandidates、target、condition、searchManifestRef を持つ。evidence は occurrenceId と一意な quote の組である。プレビュー時と適用時に版と操作内容を照合する。

## レビュー

transition は to と必要な info を指定する。REVIEW_PENDING の指摘に対し、別担当者が review を記録する。verdict は CONFIRM、REFUTE、UNRESOLVED のいずれかとし、evidenceRefs と必要に応じて追加の evidence を指定する。axes は otherChapter、exception、priority、scope、type、timing、interpretation、reachability、assumptions、formalization、verification の各項目について state と reason を持つ。state は CHECKED、UNKNOWN、NOT_APPLICABLE である。

未定義の確定には searchRunId と明示的な unresolvedReferenceRefs が必要である。原文の確認範囲は graph の scan review から取得する。未解析範囲、未解決参照、探索打切り、未知の反証観点を残したまま確定できない。検索結果がゼロでも不存在は証明しない。

CONFIRMED には info に rootCause と authority=designer を指定する。REFUTED には反証レビューが必要である。FIX_PLANNED は approvedTarget、FIX_VERIFIED は fixEvidence、regressionSource、impactReassessed を要求する。fix-review は別担当者が evidence と residualAssessment を記録する。CLOSED には residualChecked=true を要求する。担当者名はローカル入力であり、認証済みの組織権限を保証しない。

## 統合と変更

similar は構造キーによる重複候補を検索する。merge は keep と drop、split は parts の各 findingId と condition を指定し、全対象の expectedRevisions を渡す。状態変更は履歴に残る。graph が変更された指摘は mark-stale の後、refresh で現行の source と evidence を再指定して再開する。別 binding の指摘は rebase で priorBinding と現行の source、evidence を指定して再評価する。旧判断を自動継承しない。

局所試験は `python -B -m unittest discover -s tests -p test_finding_workbench.py`。合成測定は `python -B tests/benchmark_finding_workbench.py`。実ブラウザ受入、全既存機能との統合照合、認証された設計者権限は未検証である。
