# 半導体ルールDSL実行契約 v0.43（EXT-108候補）
## 1. 境界
12のsael-expr-v1を置換しない。90の型付きASTを使用し、ルールは構造化JSON wrapperとする。新しい自由記述構文は導入しない。M3評価、M4 AI連携。既存record schema v1は変更しない。
## 2. Wrapper
RuleProgram {version:"rule-1",ruleId,profileId,componentRef,domainRef,kind,condition,assertion,bindings}。kind=invariant/forbid_event/hold/transition。condition/assertionはsael-expr-v1のBool式。forbid_eventのassertionは禁止事象の否定であり二重否定しない。bindingsはalias→{symbolRef,phase,cycleOffset,typeRef}。phaseはpre_sample/sampled/post_update。初期subsetは同一domain同一edge(offset=0)のみ。別edge/prev/別domainはunsupported。構造forbid_dependencyは別graph evaluator。
## 3. 型と時点
aliasはASCII識別子、重複・未解決拒否。各aliasの値を同じeventの指定phaseから取得し、postをpreに代用しない。Boolと1bit Bitsを暗黙変換しない。Bitsの算術、cast、slice、concatは12/90に従い未対応。抽象UInt occupancy/pointerとBool受付は明示的な観測adapter契約が必要。X/ZからBoolへの変換はunknown、0扱い禁止。UIntの減算は負値error。FIFO更新はpre_occ + write_count - read_countの順で計算、countは明示UInt adapter。型検査は条件falseでも両式全体に実施。
## 4. 評価順
parse→bind→typecheck→capability→condition→assertion→結果。静的error/unsupported/limitはconditionで隠さない。条件falseはnot_applicable、unknownはunknown、trueならassertion評価。実行時assertionは条件true時だけ取得・評価。true/falseはpass/fail、unknown/unsupported/error/limitはunknownと詳細理由。環境違反は別軸、未実行とstaleは評価値ではない。Bool三値AND/ORは90候補に従うがerror/unsupported/limitを隠さない。欠落値とX/Zは診断区別。
## 5. FIFO候補
REQ-FIFO-003/007: condition rst && full && wr_req、assertion !wr_accept。rstはrst_n=1を意味するsampled Bool、fullはpre_sample、wr_req/acceptはsampled。REQ-FIFO-004: condition true、assertion post_occ >= zero && post_occ <= depth（UInt）。更新式はrst条件下で post_occ == pre_occ + wr_count - rd_count。REQ-FIFO-008: condition rst && !rd_accept、assertion post_data === pre_data（同幅同符号Bits）。REQ-FIFO-006: condition rst && wr_accept、assertion post_ptr == wrap_inc(pre_ptr, depth)。reset edgeは別ルール。これらはサンプル仕様由来候補、承認済みgoldではない。
## 6. 実行と証跡
RuleEvaluation {ruleId,revision,snapshotId,profileId,scopeDigest,programDigest,inputDigest,evaluatorVersion,eventRef,status,reason,observations,diagnostics}。期待値と実測を別保持。対象eventが0ならpassにしない。集約はfail優先、unknown/not_runが残ればincomplete、全非適用はnot_applicable、適用passがあり残り非適用ならscoped_pass。有限traceは証明ではない。staleは現行集計から除外し未評価として扱う。
## 7. 安全と性能
eval/任意関数/IO禁止。90の深さ128、AST10000、Bits4096を暫定上限。整数桁数1024、演算結果4096桁、event数100000を追加候補。超過はlimit、部分結果に完了表示禁止。AST cacheはprogram/symbol/profile/evaluator digest、値cacheはevent/input digestを追加。cancelと予算をevent境界で確認。
## 8. UI/API
既存design rule評価API候補を使用。式editorはalias補完、型/phase表示、原文リンク、診断span、反例eventの波形同期。自然言語からの変換はdraftのみ。承認前に差分と固定vectorを提示。正式schema/API/DDLは未確定。
## 9. 既存90との整合
SYS-90-01の8bit overflowは将来の明示幅算術またはSV adapter試験とし、初期DSLではunsupportedを期待する修正候補。EXPR-D01のInt 255+1=256を維持。既存90の本文は未変更。独立レビュー・実装・実行未済。
