# 設計意図・判断・禁止事項契約 v0.42（候補）
EXT-101/102/142。01/12/26を補完。既存record v1を変更しない。MVPは閲覧・手動候補、機械評価はM3以降、AI gateはM4候補。
## 型
DesignDecision {id,revision,owner,title,profileId,componentRef,instancePath|null,question,alternatives:[{id,description,tradeoffs,disposition}],selectedAlternativeId|null,rationale,requirementRefs,sourceAnchorRefs,assumptionRefs,supersedesRef|null}。disposition=selected/rejected/deferred。選択は最大1、未決はnull。却下理由必須。設計者の理由が未確認ならunknownとしAIで補完しない。
DesignRule {id,revision,decisionRef,profileId,componentRef,instancePath|null,kind,scope,condition,predicate,observation,requirementRefs,sourceAnchorRefs,severity}。kind=invariant/forbid_event/forbid_dependency/hold/transition。severity=error/warning。自然言語は非評価、式は12/90の許可構文のみ。observation={domainRef,event,cycleOffset,phase}、phase=pre_sample/sampled/post_update。構造ルールはobservation=null、依存種別と方向、対象slice、直接/推移、FF境界を明示。
## 承認と履歴
既存Reviewを再利用する候補。入力lifecycleで承認しない。decision/ruleの意味digest、profileDigest、根拠閉包を照合。draft→reviewed→approvedは人の有効Reviewで導出。却下は履歴保持。変更はrevision増加、旧承認stale。supersedesは同一scopeの明示関係、循環禁止。旧案の再提案は理由・変更根拠を提示し人が判断、永久禁止にしない。承認済み判断だけで新しい規範要求を自動作成しない。
## 評価
scope解決→型検査→適用条件→観測→predicate。適用条件falseはnot_applicable、unknownはunknown。適用trueでpredicate true/falseはpass/fail（対象観測に限る）。forbid_eventは禁止事象の否定を評価、forbid_dependencyは対象graphの完全性確認後に経路存在を検査。経路発見はfail、完全な対象graphで経路なしはpass、不完全でなしはunknown。未実行not_run、旧結果stale。有限traceのpassは全到達状態の証明ではない。環境仮定違反は別診断。複数ruleの矛盾は候補として表示し優先順位を勝手に決めない。
## FIFO例（説明用、理由は未承認）
Full時の同時Read/WriteでWriteを受理しないという仕様から、sampledのfull && wr_en && rst_nなら !wr_accept を候補化。Read側からの組合せ依存を避けるという理由は設計者確認待ち。構造依存禁止は機能要求から自動導出しない。occupancy範囲はpost_update、rd_data holdはreset非成立かつread非受付時。実際のsignal型・scopeは解決必須。
## API/DB候補
GET /design-decisions、/design-rules、/design-rules/{id}/evaluations はsnapshot/profile/cursor必須契約に従う。書込は既存proposal/review経由、expectedSnapshotIdとrevision CAS。派生index decision(id,revision,snapshot,profile,digest)、alternative(decision,revision,id)、rule(decisionRef,scopeDigest)、rule_result(ruleId,scopeDigest,evaluatorVersion,runId,status,evidenceRef)。正本はsidecar、index再生成可能。正式DDL/OpenAPI未確定。
## UI
仕様とRTLの左右比較を維持。判断タブに選択案・却下案・理由・根拠・適用scope・承認状態。ルールタブに条件/位相/結果/反例、未評価とPASSを区別。選択から原文/RTL/検証へ移動。変更時は影響差分、旧承認、再評価対象を表示。AIには有効判断と未決事項を別々に渡す。
## 受入
正常対照、違反、unknown、非適用、未実行、stale、構造graph不完全、却下案再提案、承認偽装、scope違い、循環、CAS競合を試験。正式schema、実装、独立レビュー未済。

## EXT-101 閲覧実装の範囲
Core は `contracts/schemas/design-decision-candidate.schema.json` の候補を検査し、選択案、代替案、理由、要求・原文参照、版を分離して返す。原文と要求の参照は表示対象スナップショットで照合する。理由が `unknown` の場合は未確認として表示する。理由の記載は人による承認を意味しない。

ローカル API の `GET /api/v1/design-decisions` は `profile` と `snapshot` を必須とし、登録済み JSON artifact の `artifact` または候補配列の `records` を受け取る。artifact は 1 MiB、2000 行、100 件まで、直接入力は 16000 文字まで。単一候補オブジェクトは artifact 入力でも読める。WorkBench の「設計判断」から登録済み JSON または直接入力を閲覧できる。

同じ ID の版履歴、参照先の欠落、循環、異なる component への supersedes を表示時に検査する。候補の保存・承認・規範要求の生成、profile/instance 単位の承認失効管理、設計ルール評価はこの閲覧機能の対象外。正式 API/schema の採用を意味しない。
