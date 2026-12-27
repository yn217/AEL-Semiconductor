# AIルール遵守・変更ゲート契約 v0.47（EXT-136/137/138候補）
## 1. 責任境界
14/85/86を補完。M4候補。AEL内AIはdraftのみ。外部Codex/Claudeは別権限の編集者であり、MCP接続だけでは編集を強制制御できない。保護対象への反映は独立CI/保護branch/人承認で制御する導入案。未設定なら advisory と表示し強制済みと称しない。
## 2. 作業前契約
ChangeSession {id,baseSnapshotId,profileId,baseCommit,actorRef,declaredScope,allowedPaths,contractDigest,policyVersion,expiresAt,revision}。Coreが対象要求、設計判断、禁止事項、時間契約、例外、依存閉包、必要検査を列挙。ContextManifestと別に RuleObligation {id,ruleRef,scopeDigest,requiredCheckRefs,applicability,sourceRefs} を生成。AIが自己選択したルール一覧を正本にしない。必須資料欠落・未承認例外・予算不足は分割またはblocked。受領記録は理解・遵守証明ではない。
## 3. 変更範囲
編集前にbaseを固定。編集後は実diffを独立取得し、追加/削除/rename、include、define、parameter、生成物、制約、テスト、検査設定変更を含め影響閉包を再計算。宣言外変更はblocked、scope拡張は新契約と再評価。未追跡入力や解析不能はunknown。path正規化・symlink・許可範囲は97に従う。base更新はstale、再base後に再取得。変更なしはno_changeで実装完了扱いしない。
## 4. 検査計画
GatePlan {sessionRef,baseCommit,candidateTreeDigest,profileRefs,policyDigest,obligationIds,checks:[{id,kind,inputDigest,required,obligationRefs,runnerRef}]}。検査種別はschema/参照/型/依存/DSL/temporal/RTL compile/lint/simulation/formal/独立レビュー。実装段階で利用可能なrunnerを登録。必須検査が未実装ならblocked、任意検査への格下げ禁止。検査対象を変更したAIが期待値・必須性・検査runnerを同時に変更して合格を作ることを防ぐ。正当な検査変更は別レビューと旧版対照が必要。
## 5. 証跡
GateResult {checkId,planDigest,candidateTreeDigest,inputDigest,runnerVersion,executionId,status,artifactRefs,diagnostics}。独立runnerが生成し、AI出力は候補のみ。exit0だけでPASSにしない。必要checkpointと対象範囲を確認。欠落/重複/未知ID/旧digest/未信頼runnerを拒否。FAILはblocked、unknown/not_run/timeout/partialはincomplete、全必須PASSかつ有効な人レビューでeligible。非適用は承認済み適用根拠がある場合のみ除外。必須集合空は明示したno_required_checksレビューなしにeligible不可。例外は既存Waiver契約、期限・scope・digest一致を確認しwaivedとPASSを区別。
## 6. 状態遷移と競合
draft→contract_ready→editing→submitted→checking→needs_review→eligible→applied。blocked/incomplete/stale/canceledは別状態。eligibleは反映済みではない。反映直前にbase ref、candidate digest、policy、review、waiver期限を再照合しCAS。失敗は再検査。lease/attempt/cursorは85を再利用、後着結果拒否。独立タスク継続。人承認は対象digestに束縛しAIに承認権限を与えない。
## 7. 外部連携候補
MCP read: get_change_contract/list_rule_obligations/get_gate_status。draft: submit_change_manifest。CLI候補 ael gate plan/check/status（実装未済）。外部CIは保護されたpolicyとrunnerで実diffを再取得し、信頼境界外の自己申告を使用しない。ローカルhookのみでは迂回可能。CI設定変更、管理者迂回、外部直接書込は別監査対象。秘密情報やRTL外部送信は87/97に従う。
## 8. UI・性能
対象ルール総数、検査済み、未処理、違反、unknown、stale、waivedを別表示。ルールから原文/変更箇所/証跡へ移動。変更前後のscope差を表示。キャッシュは完全な入力/runner/policy digest一致時のみ再利用、変更影響で無効化。独立検査並列、予算停止partial。既存MVP維持、正式schema/API/DDL未確定。
## 9. 受入
正常対照と迂回変異を対で確認。AIが全ルールを読んだこと自体は証明できない。保証範囲は登録済み義務と実行された検査に限定。実CI・MCP・RTL・独立レビュー未実施。
