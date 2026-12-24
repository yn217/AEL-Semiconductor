# AEL 全仕様・担当Issue対応表

基準: [`ab0897d`](https://github.com/yn217/AEL--Semiconductor/commit/ab0897d6bc2b5124cae7526231b40e4a86ed3eaf) ｜ 進捗の入口: [#13](https://github.com/yn217/AEL--Semiconductor/issues/13) ｜ [機械可読版](specification-issue-map.json)

## この表が網羅する範囲

- `docs/` 配下に基準版で存在したMarkdown **237件**（直下233件＋下位4件）を、ファイルごとに主担当Issueへ割り当てた。設計、受入、レビュー台帳、モック紹介、計測報告を含むので、237件はいずれも独立した仕様要求という意味ではない。
- `api/`・`schemas/`・`db/`・`tests/contracts/` 配下の **136ファイル**を、公開契約、候補、ベクタ、参考ランナーを混同せず追跡するため併記した。別枠で評価用IP仕様・案内を含む残りのMarkdown 11件と、`docs/` の測定・台帳JSON 15件も索引化。画像、アプリ実装、fixtureの実データ、一般試験は仕様ファイル数に加えない。
- 拡張 **60 ID** を候補として原文・担当につないだ。「拡張IDの数」は上のファイル数に加算しない。既存のREM 55件、PRD、AT/UIA、M2追加受入は重複起票せず、[#13](https://github.com/yn217/AEL--Semiconductor/issues/13)と個々のIssueで参照する。
- 主担当は進捗を記録する場所であり、仕様書の節をすべて受入済みという意味ではない。番号が衝突する `34`〜`38` はフルパスで区別。正本/候補の優先順位はこの表では変更しない。

**進捗の読み方:** 各Issueで (1) 製品実装あり／一部／候補のみ／未照合、(2) 実行した受入と未実行の条件、(3) 独立レビューを分けて記録する。この表の100%は対象ファイルの担当割当のみで、実装率は未確定。条項レベルの既存台帳は [readiness-trace-matrix](readiness-trace-matrix.md)、不足は [横断レビュー](specification-cross-review-plan.md) と [#38](https://github.com/yn217/AEL--Semiconductor/issues/38) で追跡。

## 主担当ごとのファイル一覧

### [#1](https://github.com/yn217/AEL--Semiconductor/issues/1) GUI改善: Workbenchのボタンを作業別タブ・メニュー・操作グループに再編する

**仕様・資料**
- [workbench-task-centered-redesign-v1.md](../docs/workbench-task-centered-redesign-v1.md)
- [workbench-task-flow-proposal.md](../docs/workbench-task-flow-proposal.md)

**機械契約・試験資料**
- [tests/contracts/workbench-scenarios.json](../tests/contracts/workbench-scenarios.json)

### [#2](https://github.com/yn217/AEL--Semiconductor/issues/2) Workbench GUI: ボタン配置を操作内容ごとのタブ・グループに整理する（配置ルールと全ボタンの移設先）

**仕様・資料**
- [workbench-command-grouping-implementation.md](../docs/workbench-command-grouping-implementation.md)
- [workbench-command-grouping-ribbon-contract.md](../docs/workbench-command-grouping-ribbon-contract.md)


### [#13](https://github.com/yn217/AEL--Semiconductor/issues/13) [進捗台帳] AEL仕様を実装・受入単位で追跡（M0〜M5）

**仕様・資料**
- [01-product-requirements.md](../docs/01-product-requirements.md)
- [05-acceptance.md](../docs/05-acceptance.md)
- [100-product-integration-acceptance.md](../docs/100-product-integration-acceptance.md)
- [11-mvp-implementation-plan.md](../docs/11-mvp-implementation-plan.md)
- [35-acceptance-audit.md](../docs/35-acceptance-audit.md)
- [37-mvp-readiness.md](../docs/37-mvp-readiness.md)
- [implementation-readiness-backlog.md](../docs/implementation-readiness-backlog.md)
- [implementation-readiness-gate.md](../docs/implementation-readiness-gate.md)
- [readiness-detail-obligations.md](../docs/readiness-detail-obligations.md)
- [readiness-trace-matrix.md](../docs/readiness-trace-matrix.md)
- [specification-backlog.md](../docs/specification-backlog.md)
- [specification-closeout-20261217.md](../docs/specification-closeout-20261217.md)

**機械契約・試験資料**
- [tests/contracts/acceptance-evidence.json](../tests/contracts/acceptance-evidence.json)
- [tests/contracts/remaining-work.json](../tests/contracts/remaining-work.json)
- [tests/contracts/specification-review-inventory-v092.json](../tests/contracts/specification-review-inventory-v092.json)
- [tests/contracts/specification-review-inventory.json](../tests/contracts/specification-review-inventory.json)

### [#15](https://github.com/yn217/AEL--Semiconductor/issues/15) [M0–M1] 起動・ローカル配布と両OS再現

**仕様・資料**
- [04-architecture.md](../docs/04-architecture.md)
- [27-browser-workbench-runtime.md](../docs/27-browser-workbench-runtime.md)
- [32-installation-and-operations.md](../docs/32-installation-and-operations.md)
- [38-technology-spike.md](../docs/38-technology-spike.md)


### [#16](https://github.com/yn217/AEL--Semiconductor/issues/16) [M0–M2] 仕様↔RTLの双方向比較・複数範囲

**仕様・資料**
- [03-workbench.md](../docs/03-workbench.md)
- [21-workbench-component-contract.md](../docs/21-workbench-component-contract.md)
- [29-browser-comparison-workflows.md](../docs/29-browser-comparison-workflows.md)


### [#17](https://github.com/yn217/AEL--Semiconductor/issues/17) [M0–M2] 選択・履歴・Followと応答順競合

**仕様・資料**
- [07-workbench-interaction-detail.md](../docs/07-workbench-interaction-detail.md)


### [#18](https://github.com/yn217/AEL--Semiconductor/issues/18) [M1] 要求・パタン・リンクの正本、型、参照整合

**仕様・資料**
- [02-trace-model.md](../docs/02-trace-model.md)
- [08-specification-authoring.md](../docs/08-specification-authoring.md)
- [19-schema-contract.md](../docs/19-schema-contract.md)

**機械契約・試験資料**
- [schemas/project.schema.json](../contracts/schemas/project.schema.json)
- [schemas/record-bundle.schema.json](../contracts/schemas/record-bundle.schema.json)
- [schemas/record.schema.json](../contracts/schemas/record.schema.json)

### [#19](https://github.com/yn217/AEL--Semiconductor/issues/19) [M1] Markdown/SVの精密座標とアンカー再解決

**仕様・資料**
- [10-link-resolution-and-impact.md](../docs/10-link-resolution-and-impact.md)
- [13-sv-ingestion-contract.md](../docs/13-sv-ingestion-contract.md)
- [28-search-and-snapshot-engine.md](../docs/28-search-and-snapshot-engine.md)
- [graph-fast-search-contract.md](../docs/graph-fast-search-contract.md)
- [incremental-rtl-analysis-contract.md](../docs/incremental-rtl-analysis-contract.md)

**機械契約・試験資料**
- [tests/contracts/check_graph_fast_search.mjs](../tests/contracts/check_graph_fast_search.mjs)
- [tests/contracts/check_incremental_rtl_analysis.mjs](../tests/contracts/check_incremental_rtl_analysis.mjs)
- [tests/contracts/graph-fast-search-vectors.json](../tests/contracts/graph-fast-search-vectors.json)
- [tests/contracts/incremental-rtl-analysis-vectors.json](../tests/contracts/incremental-rtl-analysis-vectors.json)

### [#20](https://github.com/yn217/AEL--Semiconductor/issues/20) [M1] SQLite索引・snapshot APIと公開切替

**仕様・資料**
- [20-api-index-cli-contract.md](../docs/20-api-index-cli-contract.md)

**機械契約・試験資料**
- [api/openapi.json](../contracts/api/openapi.json)
- [db/index-v1.sql](../contracts/db/index-v1.sql)

### [#21](https://github.com/yn217/AEL--Semiconductor/issues/21) [M1] オフラインCLI/CI診断と再現性

**仕様・資料**
- [deterministic-check-engine-contract.md](../docs/deterministic-check-engine-contract.md)

**機械契約・試験資料**
- [tests/contracts/check_deterministic_check_engine.mjs](../tests/contracts/check_deterministic_check_engine.mjs)
- [tests/contracts/deterministic-check-engine-vectors.json](../tests/contracts/deterministic-check-engine-vectors.json)

### [#22](https://github.com/yn217/AEL--Semiconductor/issues/22) [M1–M2] 同期FIFOの独立期待値と実RTL/SVA故障対照

**仕様・資料**
- [22-fixture-test-oracles.md](../docs/22-fixture-test-oracles.md)
- [36-fifo-simulation.md](../docs/36-fifo-simulation.md)
- [ip-independent-oracle-contract.md](../docs/ip-independent-oracle-contract.md)

**機械契約・試験資料**
- [tests/contracts/fifo-decision-oracle.json](../tests/contracts/fifo-decision-oracle.json)
- [tests/contracts/fifo-oracle-sequences.json](../tests/contracts/fifo-oracle-sequences.json)
- [tests/contracts/ip-oracle-scenarios.json](../tests/contracts/ip-oracle-scenarios.json)
- [tests/contracts/check_fifo_oracle_sequences.mjs](../tests/contracts/check_fifo_oracle_sequences.mjs)

### [#23](https://github.com/yn217/AEL--Semiconductor/issues/23) [M2] 検証マトリクス・適用性・集計の根拠

**仕様・資料**
- [09-verification-planning.md](../docs/09-verification-planning.md)
- [24-verification-completeness-algorithm.md](../docs/24-verification-completeness-algorithm.md)
- [verification-obligation-discovery-contract.md](../docs/verification-obligation-discovery-contract.md)

**機械契約・試験資料**
- [tests/contracts/verification-discovery-cases.json](../tests/contracts/verification-discovery-cases.json)

### [#24](https://github.com/yn217/AEL--Semiconductor/issues/24) [M2] 検証パタン・証跡の取り込みと判定の分離

**仕様・資料**
- [25-eda-constraints-and-evidence.md](../docs/25-eda-constraints-and-evidence.md)


### [#25](https://github.com/yn217/AEL--Semiconductor/issues/25) [M2] 関連付け承認・変更差分・古い版との競合

**仕様・資料**
- [30-link-review-and-diff-detail.md](../docs/30-link-review-and-diff-detail.md)
- [eco-change-impact-contract.md](../docs/eco-change-impact-contract.md)
- [spec-change-consistency-contract.md](../docs/spec-change-consistency-contract.md)

**機械契約・試験資料**
- [tests/contracts/eco-change-impact-vectors.json](../tests/contracts/eco-change-impact-vectors.json)

### [#26](https://github.com/yn217/AEL--Semiconductor/issues/26) [M2] 組合せの正式型・API・DB・再送/移行

**仕様・資料**
- [combination-api-detail.md](../docs/combination-api-detail.md)
- [combination-api-storage-contract.md](../docs/combination-api-storage-contract.md)
- [combination-catalog-contract.md](../docs/combination-catalog-contract.md)
- [combination-digest-impact-contract.md](../docs/combination-digest-impact-contract.md)
- [combination-identity-review-contract.md](../docs/combination-identity-review-contract.md)
- [combination-record-contract.md](../docs/combination-record-contract.md)
- [m2-combination-integration-review.md](../docs/m2-combination-integration-review.md)
- [m2-error-diagnostic-ui-contract.md](../docs/m2-error-diagnostic-ui-contract.md)
- [m2-evidence-approval-integration-contract.md](../docs/m2-evidence-approval-integration-contract.md)
- [m2-migration-compatibility-recovery-contract.md](../docs/m2-migration-compatibility-recovery-contract.md)
- [m2-request-publication-contract.md](../docs/m2-request-publication-contract.md)
- [m2-request-registry-ddl-candidate.md](../docs/m2-request-registry-ddl-candidate.md)
- [m2-type-state-storage-contract.md](../docs/m2-type-state-storage-contract.md)
- [m2-typed-reference-storage-contract.md](../docs/m2-typed-reference-storage-contract.md)
- [m2-work-effect-receipt-candidate.md](../docs/m2-work-effect-receipt-candidate.md)
- [unified-api-contract.md](../docs/unified-api-contract.md)
- [unified-data-model-contract.md](../docs/unified-data-model-contract.md)
- [unified-storage-contract.md](../docs/unified-storage-contract.md)

**機械契約・試験資料**
- [api/combination-openapi-candidate.json](../contracts/api/combination-openapi-candidate.json)
- [db/combination-index-candidate.sql](../contracts/db/combination-index-candidate.sql)
- [db/combination-index-typed-candidate.sql](../contracts/db/combination-index-typed-candidate.sql)
- [db/combination-work-scope-candidate.sql](../contracts/db/combination-work-scope-candidate.sql)
- [db/combination-work-state-candidate.sql](../contracts/db/combination-work-state-candidate.sql)
- [db/m2-request-registry-candidate.sql](../contracts/db/m2-request-registry-candidate.sql)
- [db/m2-work-effect-receipt-candidate.sql](../contracts/db/m2-work-effect-receipt-candidate.sql)
- [schemas/combination-record-candidate.schema.json](../contracts/schemas/combination-record-candidate.schema.json)
- [tests/contracts/check_combination_identity.mjs](../tests/contracts/check_combination_identity.mjs)
- [tests/contracts/check_combination_schema.py](../tests/contracts/check_combination_schema.py)
- [tests/contracts/check_combination_storage.py](../tests/contracts/check_combination_storage.py)
- [tests/contracts/check_m2_error_ui.py](../tests/contracts/check_m2_error_ui.py)
- [tests/contracts/check_m2_migration_rehearsal.py](../tests/contracts/check_m2_migration_rehearsal.py)
- [tests/contracts/check_m2_request_registry.py](../tests/contracts/check_m2_request_registry.py)
- [tests/contracts/check_m2_typed_storage.py](../tests/contracts/check_m2_typed_storage.py)
- [tests/contracts/check_m2_work_effect_receipt.py](../tests/contracts/check_m2_work_effect_receipt.py)
- [tests/contracts/combination-api-storage-cases.json](../tests/contracts/combination-api-storage-cases.json)
- [tests/contracts/combination-digest-impact-cases.json](../tests/contracts/combination-digest-impact-cases.json)
- [tests/contracts/combination-identity-review-cases.json](../tests/contracts/combination-identity-review-cases.json)
- [tests/contracts/combination-identity-vectors.json](../tests/contracts/combination-identity-vectors.json)
- [tests/contracts/combination-schema-cases.json](../tests/contracts/combination-schema-cases.json)
- [tests/contracts/combination-semantic-cases.json](../tests/contracts/combination-semantic-cases.json)
- [tests/contracts/m2-contract-boundary-vectors.json](../tests/contracts/m2-contract-boundary-vectors.json)
- [tests/contracts/m2-contract-ownership-map.json](../tests/contracts/m2-contract-ownership-map.json)
- [tests/contracts/m2-error-catalog.json](../tests/contracts/m2-error-catalog.json)
- [tests/contracts/m2-error-ui-vectors.json](../tests/contracts/m2-error-ui-vectors.json)
- [tests/contracts/m2-evidence-approval-vectors.json](../tests/contracts/m2-evidence-approval-vectors.json)
- [tests/contracts/m2-publication-recovery-vectors.json](../tests/contracts/m2-publication-recovery-vectors.json)
- [tests/contracts/reference/combination_identity.mjs](../tests/contracts/reference/combination_identity.mjs)

### [#27](https://github.com/yn217/AEL--Semiconductor/issues/27) [M2] 手動決定表：条件・期待・根拠・CSV

**仕様・資料**
- [33-decision-table-workbench.md](../docs/33-decision-table-workbench.md)
- [decision-combination-preview.md](../docs/decision-combination-preview.md)


### [#28](https://github.com/yn217/AEL--Semiconductor/issues/28) [M2] 動作組合せ：同時・前後・重複・介入と時系列

**仕様・資料**
- [34-operation-combination-workbench.md](../docs/34-operation-combination-workbench.md)
- [cycle-accurate-temporal-contract.md](../docs/cycle-accurate-temporal-contract.md)
- [multi-cycle-operation-exploration-contract.md](../docs/multi-cycle-operation-exploration-contract.md)

**機械契約・試験資料**
- [tests/contracts/cycle-temporal-vectors.json](../tests/contracts/cycle-temporal-vectors.json)
- [tests/contracts/multi-cycle-operation-exploration-vectors.json](../tests/contracts/multi-cycle-operation-exploration-vectors.json)
- [tests/contracts/operation-combination-cases.json](../tests/contracts/operation-combination-cases.json)

### [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) [M2] 有限列挙・中断再開と仕様漏れレビュー

**仕様・資料**
- [35-operation-extraction-and-exploration.md](../docs/35-operation-extraction-and-exploration.md)
- [36-specification-gap-review-workbench.md](../docs/36-specification-gap-review-workbench.md)
- [combination-fast-exploration-contract.md](../docs/combination-fast-exploration-contract.md)
- [condition-partition-exploration-contract.md](../docs/condition-partition-exploration-contract.md)
- [implicit-specification-gap-contract.md](../docs/implicit-specification-gap-contract.md)

**機械契約・試験資料**
- [tests/contracts/check_partition_exploration.mjs](../tests/contracts/check_partition_exploration.mjs)
- [tests/contracts/combination-fast-exploration-vectors.json](../tests/contracts/combination-fast-exploration-vectors.json)
- [tests/contracts/implicit-specification-gap-vectors.json](../tests/contracts/implicit-specification-gap-vectors.json)
- [tests/contracts/m2-combination-acceptance-map.json](../tests/contracts/m2-combination-acceptance-map.json)
- [tests/contracts/partition-exploration-cases.json](../tests/contracts/partition-exploration-cases.json)
- [tests/contracts/partition-exploration-vectors.json](../tests/contracts/partition-exploration-vectors.json)
- [tests/contracts/check_combination_fast_exploration.mjs](../tests/contracts/check_combination_fast_exploration.mjs)

### [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) [M2] 製品横断受入：Windows UI・初見・性能・導入

**仕様・資料**
- [26-evaluation-and-authoring-review.md](../docs/26-evaluation-and-authoring-review.md)
- [34-workbench-runtime.md](../docs/34-workbench-runtime.md)
- [96-performance-scale.md](../docs/96-performance-scale.md)
- [97-security-confidentiality.md](../docs/97-security-confidentiality.md)
- [rendering-advanced-optimization-contract.md](../docs/rendering-advanced-optimization-contract.md)
- [rendering-performance-contract.md](../docs/rendering-performance-contract.md)
- [unified-performance-benchmark-contract.md](../docs/unified-performance-benchmark-contract.md)
- [benchmarks/core-p0-2026-12-18.md](../docs/benchmarks/core-p0-2026-12-18.md)

**機械契約・試験資料**
- [tests/contracts/rendering-advanced-cases.json](../tests/contracts/rendering-advanced-cases.json)
- [tests/contracts/rendering-performance-cases.json](../tests/contracts/rendering-performance-cases.json)

### [#31](https://github.com/yn217/AEL--Semiconductor/issues/31) [横断] STR：仕様の意味IRとRTL候補の精度・承認

**仕様・資料**
- [rtl-semantic-dependency-index-contract.md](../docs/rtl-semantic-dependency-index-contract.md)
- [spec-rtl-candidate-search-ranking-contract.md](../docs/spec-rtl-candidate-search-ranking-contract.md)
- [spec-rtl-change-tracking-impact-contract.md](../docs/spec-rtl-change-tracking-impact-contract.md)
- [spec-rtl-cross-contract-review.md](../docs/spec-rtl-cross-contract-review.md)
- [spec-rtl-integration-implementation-contract.md](../docs/spec-rtl-integration-implementation-contract.md)
- [spec-rtl-link-review-ai-exchange-contract.md](../docs/spec-rtl-link-review-ai-exchange-contract.md)
- [spec-rtl-machine-readable-schema-contract.md](../docs/spec-rtl-machine-readable-schema-contract.md)
- [spec-rtl-openapi-contract.md](../docs/spec-rtl-openapi-contract.md)
- [spec-rtl-semantic-comparison-contract.md](../docs/spec-rtl-semantic-comparison-contract.md)
- [spec-rtl-semantic-trace-contract.md](../docs/spec-rtl-semantic-trace-contract.md)
- [spec-rtl-sqlite-storage-contract.md](../docs/spec-rtl-sqlite-storage-contract.md)
- [spec-rtl-sync-fifo-fixture-contract.md](../docs/spec-rtl-sync-fifo-fixture-contract.md)
- [spec-rtl-trace-benchmark-contract.md](../docs/spec-rtl-trace-benchmark-contract.md)
- [spec-semantic-ir-contract.md](../docs/spec-semantic-ir-contract.md)

**機械契約・試験資料**
- [api/semantic-trace-openapi-candidate.json](../contracts/api/semantic-trace-openapi-candidate.json)
- [db/semantic-trace-index-candidate.sql](../contracts/db/semantic-trace-index-candidate.sql)
- [schemas/semantic-trace-candidate.schema.json](../contracts/schemas/semantic-trace-candidate.schema.json)
- [tests/contracts/semantic-trace-schema-vectors.json](../tests/contracts/semantic-trace-schema-vectors.json)
- [tests/contracts/spec-rtl-comparison-vectors.json](../tests/contracts/spec-rtl-comparison-vectors.json)
- [tests/contracts/sync-fifo-semantic-trace-vectors.json](../tests/contracts/sync-fifo-semantic-trace-vectors.json)

### [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) [M3] elaboration・4-state・到達性・複合探索

**仕様・資料**
- [12-semiconductor-language.md](../docs/12-semiconductor-language.md)
- [89-semiconductor-ir.md](../docs/89-semiconductor-ir.md)
- [90-expression-engine.md](../docs/90-expression-engine.md)
- [91-solver-reachability.md](../docs/91-solver-reachability.md)
- [92-elaborated-design.md](../docs/92-elaborated-design.md)
- [architecture-design-space-exploration-contract.md](../docs/architecture-design-space-exploration-contract.md)
- [deadlock-livelock-analysis-contract.md](../docs/deadlock-livelock-analysis-contract.md)
- [parameter-variant-exploration-contract.md](../docs/parameter-variant-exploration-contract.md)
- [reachability-exclusion-contract.md](../docs/reachability-exclusion-contract.md)
- [unified-analysis-engine-contract.md](../docs/unified-analysis-engine-contract.md)

**機械契約・試験資料**
- [tests/contracts/analysis-engine-cases.json](../tests/contracts/analysis-engine-cases.json)
- [tests/contracts/architecture-design-space-vectors.json](../tests/contracts/architecture-design-space-vectors.json)
- [tests/contracts/deadlock-livelock-vectors.json](../tests/contracts/deadlock-livelock-vectors.json)
- [tests/contracts/parameter-variant-vectors.json](../tests/contracts/parameter-variant-vectors.json)
- [tests/contracts/reachability-exclusion-vectors.json](../tests/contracts/reachability-exclusion-vectors.json)

### [#33](https://github.com/yn217/AEL--Semiconductor/issues/33) [M3] 非同期FIFOとAXI・UVM/EDA・半導体固有契約

**仕様・資料**
- [31-evaluation-ip-fixtures.md](../docs/31-evaluation-ip-fixtures.md)
- [async-fifo-event-oracle-contract.md](../docs/async-fifo-event-oracle-contract.md)
- [async-fifo-exploration-contract.md](../docs/async-fifo-exploration-contract.md)

**機械契約・試験資料**
- [tests/contracts/async-fifo-clock-vectors.json](../tests/contracts/async-fifo-clock-vectors.json)
- [tests/contracts/async-fifo-event-vectors.json](../tests/contracts/async-fifo-event-vectors.json)
- [tests/contracts/check_async_fifo_clock.mjs](../tests/contracts/check_async_fifo_clock.mjs)
- [tests/contracts/check_async_fifo_events.mjs](../tests/contracts/check_async_fifo_events.mjs)

### [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) [M4] AI検証候補・独立反証・判断レビュー

**仕様・資料**
- [14-ai-harness.md](../docs/14-ai-harness.md)
- [15-hardware-verification-library.md](../docs/15-hardware-verification-library.md)
- [79-ai-spec-authoring.md](../docs/79-ai-spec-authoring.md)
- [80-ai-spec-review.md](../docs/80-ai-spec-review.md)
- [81-ai-verification-generation.md](../docs/81-ai-verification-generation.md)
- [82-verification-equivalence.md](../docs/82-verification-equivalence.md)
- [83-spec-completeness.md](../docs/83-spec-completeness.md)
- [84-rtl-intent-extraction.md](../docs/84-rtl-intent-extraction.md)
- [85-agent-orchestration.md](../docs/85-agent-orchestration.md)
- [86-ai-context-management.md](../docs/86-ai-context-management.md)
- [87-ai-provider-adapter.md](../docs/87-ai-provider-adapter.md)
- [88-ai-quality-regression.md](../docs/88-ai-quality-regression.md)
- [ai-change-gate-contract.md](../docs/ai-change-gate-contract.md)
- [ai-evidence-reliability-contract.md](../docs/ai-evidence-reliability-contract.md)
- [ai-harness-prompt-contract.md](../docs/ai-harness-prompt-contract.md)
- [context-dependency-contract.md](../docs/context-dependency-contract.md)
- [independent-interpretation-contract.md](../docs/independent-interpretation-contract.md)
- [long-running-agent-recovery-contract.md](../docs/long-running-agent-recovery-contract.md)
- [parallel-agent-conflict-contract.md](../docs/parallel-agent-conflict-contract.md)
- [verification-code-generation-contract.md](../docs/verification-code-generation-contract.md)
- [verification-gap-refutation-contract.md](../docs/verification-gap-refutation-contract.md)
- [verification-pattern-reduction-contract.md](../docs/verification-pattern-reduction-contract.md)

**機械契約・試験資料**
- [tests/contracts/ai-change-gate-vectors.json](../tests/contracts/ai-change-gate-vectors.json)
- [tests/contracts/ai-evidence-reliability-vectors.json](../tests/contracts/ai-evidence-reliability-vectors.json)
- [tests/contracts/ai-harness-cases.json](../tests/contracts/ai-harness-cases.json)
- [tests/contracts/check_ai_evidence_reliability.mjs](../tests/contracts/check_ai_evidence_reliability.mjs)
- [tests/contracts/check_context_dependency.mjs](../tests/contracts/check_context_dependency.mjs)
- [tests/contracts/check_pattern_reduction.mjs](../tests/contracts/check_pattern_reduction.mjs)
- [tests/contracts/context-dependency-vectors.json](../tests/contracts/context-dependency-vectors.json)
- [tests/contracts/independent-interpretation-reference.mjs](../tests/contracts/independent-interpretation-reference.mjs)
- [tests/contracts/independent-interpretation-vectors.json](../tests/contracts/independent-interpretation-vectors.json)
- [tests/contracts/long-running-agent-recovery-reference.mjs](../tests/contracts/long-running-agent-recovery-reference.mjs)
- [tests/contracts/long-running-agent-recovery-vectors.json](../tests/contracts/long-running-agent-recovery-vectors.json)
- [tests/contracts/parallel-agent-conflict-reference.mjs](../tests/contracts/parallel-agent-conflict-reference.mjs)
- [tests/contracts/parallel-agent-conflict-vectors.json](../tests/contracts/parallel-agent-conflict-vectors.json)
- [tests/contracts/pattern-reduction-cases.json](../tests/contracts/pattern-reduction-cases.json)
- [tests/contracts/pattern-reduction-vectors.json](../tests/contracts/pattern-reduction-vectors.json)
- [tests/contracts/verification-code-generation-reference.mjs](../tests/contracts/verification-code-generation-reference.mjs)
- [tests/contracts/verification-code-generation-vectors.json](../tests/contracts/verification-code-generation-vectors.json)
- [tests/contracts/verification-gap-refutation-vectors.json](../tests/contracts/verification-gap-refutation-vectors.json)

### [#35](https://github.com/yn217/AEL--Semiconductor/issues/35) [M4] 既存の図面・波形エディタとMCPの連携

**仕様・資料**
- [17-diagram-timing-and-diff-viewer.md](../docs/17-diagram-timing-and-diff-viewer.md)
- [95-external-integration.md](../docs/95-external-integration.md)
- [ael-interoperability.md](../docs/ael-interoperability.md)


### [#36](https://github.com/yn217/AEL--Semiconductor/issues/36) [M5] L2・NoC・統合SoCの独立評価

**仕様・資料**
- [99-soc-evaluation-fixture.md](../docs/99-soc-evaluation-fixture.md)

**機械契約・試験資料**
- [tests/contracts/system-integration-detail-cases.json](../tests/contracts/system-integration-detail-cases.json)
- [tests/contracts/system-integration-oracles.json](../tests/contracts/system-integration-oracles.json)

### [#37](https://github.com/yn217/AEL--Semiconductor/issues/37) [M5] 実案件導入：文書・STA/CDC・負荷・復旧

**仕様・資料**
- [16-document-import-and-viewer.md](../docs/16-document-import-and-viewer.md)
- [94-schema-migration.md](../docs/94-schema-migration.md)
- [98-backup-recovery.md](../docs/98-backup-recovery.md)
- [legacy-design-onboarding-contract.md](../docs/legacy-design-onboarding-contract.md)
- [benchmarks/bundle-validation-2026-12-18.md](../docs/benchmarks/bundle-validation-2026-12-18.md)

**機械契約・試験資料**
- [tests/contracts/legacy-design-onboarding-vectors.json](../tests/contracts/legacy-design-onboarding-vectors.json)

### [#38](https://github.com/yn217/AEL--Semiconductor/issues/38) [候補] 追加仕様の実装対象選定と横断レビュー

**仕様・資料**
- [cross-contract-static-audit.md](../docs/cross-contract-static-audit.md)
- [extended-specification-roadmap.md](../docs/extended-specification-roadmap.md)
- [specification-cross-review-plan.md](../docs/specification-cross-review-plan.md)
- [specification-cross-review-round1.md](../docs/specification-cross-review-round1.md)
- [specification-cross-review-round2.md](../docs/specification-cross-review-round2.md)
- [unified-implementation-task-contract.md](../docs/unified-implementation-task-contract.md)

**機械契約・試験資料**
- [tests/contracts/extended-specification-roadmap.json](../tests/contracts/extended-specification-roadmap.json)

### [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) [詳細仕様] 半導体ドメイン契約：CSR・数値・インターフェース・CDCからSoCまで

**仕様・資料**
- [37-register-map-workbench.md](../docs/37-register-map-workbench.md)
- [38-datapath-numeric-contract.md](../docs/38-datapath-numeric-contract.md)
- [39-interface-contract-workbench.md](../docs/39-interface-contract-workbench.md)
- [40-clock-reset-domain-workbench.md](../docs/40-clock-reset-domain-workbench.md)
- [41-fsm-contract.md](../docs/41-fsm-contract.md)
- [42-memory-contract.md](../docs/42-memory-contract.md)
- [43-arbitration-contract.md](../docs/43-arbitration-contract.md)
- [44-configuration-contract.md](../docs/44-configuration-contract.md)
- [45-interrupt-contract.md](../docs/45-interrupt-contract.md)
- [46-ras-contract.md](../docs/46-ras-contract.md)
- [47-power-contract.md](../docs/47-power-contract.md)
- [48-performance-contract.md](../docs/48-performance-contract.md)
- [49-dft-contract.md](../docs/49-dft-contract.md)
- [50-address-space-contract.md](../docs/50-address-space-contract.md)
- [51-transaction-ordering-contract.md](../docs/51-transaction-ordering-contract.md)
- [52-coherency-contract.md](../docs/52-coherency-contract.md)
- [53-chiplet-contract.md](../docs/53-chiplet-contract.md)
- [54-soc-consistency-contract.md](../docs/54-soc-consistency-contract.md)
- [backpressure-propagation-contract.md](../docs/backpressure-propagation-contract.md)
- [bit-mapping-trace-contract.md](../docs/bit-mapping-trace-contract.md)
- [clock-power-physical-consistency-contract.md](../docs/clock-power-physical-consistency-contract.md)
- [design-intent-rule-contract.md](../docs/design-intent-rule-contract.md)
- [hardware-domain-integration-detail.md](../docs/hardware-domain-integration-detail.md)
- [hw-fw-consistency-contract.md](../docs/hw-fw-consistency-contract.md)
- [ip-cross-consistency-contract.md](../docs/ip-cross-consistency-contract.md)
- [ip-integration-review-contract.md](../docs/ip-integration-review-contract.md)
- [ip-reuse-product-variant-contract.md](../docs/ip-reuse-product-variant-contract.md)
- [performance-model-execution-contract.md](../docs/performance-model-execution-contract.md)
- [project-design-rule-contract.md](../docs/project-design-rule-contract.md)
- [resource-ownership-contract.md](../docs/resource-ownership-contract.md)
- [semiconductor-rule-dsl-contract.md](../docs/semiconductor-rule-dsl-contract.md)
- [signal-validity-contract.md](../docs/signal-validity-contract.md)
- [transaction-lifecycle-contract.md](../docs/transaction-lifecycle-contract.md)

**機械契約・試験資料**
- [tests/contracts/backpressure-propagation-vectors.json](../tests/contracts/backpressure-propagation-vectors.json)
- [tests/contracts/bit-mapping-trace-vectors.json](../tests/contracts/bit-mapping-trace-vectors.json)
- [tests/contracts/clock-power-physical-consistency-vectors.json](../tests/contracts/clock-power-physical-consistency-vectors.json)
- [tests/contracts/design-intent-rule-cases.json](../tests/contracts/design-intent-rule-cases.json)
- [tests/contracts/hardware-domain-detail-part1.json](../tests/contracts/hardware-domain-detail-part1.json)
- [tests/contracts/hardware-domain-detail-part2.json](../tests/contracts/hardware-domain-detail-part2.json)
- [tests/contracts/hw-fw-consistency-vectors.json](../tests/contracts/hw-fw-consistency-vectors.json)
- [tests/contracts/ip-integration-review-vectors.json](../tests/contracts/ip-integration-review-vectors.json)
- [tests/contracts/ip-reuse-product-variant-vectors.json](../tests/contracts/ip-reuse-product-variant-vectors.json)
- [tests/contracts/performance-model-execution-vectors.json](../tests/contracts/performance-model-execution-vectors.json)
- [tests/contracts/project-rule-acceptance-vectors.json](../tests/contracts/project-rule-acceptance-vectors.json)
- [tests/contracts/resource-ownership-vectors.json](../tests/contracts/resource-ownership-vectors.json)
- [tests/contracts/rule-dsl-vectors.json](../tests/contracts/rule-dsl-vectors.json)
- [tests/contracts/signal-validity-vectors.json](../tests/contracts/signal-validity-vectors.json)
- [tests/contracts/transaction-lifecycle-vectors.json](../tests/contracts/transaction-lifecycle-vectors.json)

### [#40](https://github.com/yn217/AEL--Semiconductor/issues/40) [詳細仕様] 検証環境の詳細：UVM・coverage・formal・波形・signoff

**仕様・資料**
- [55-uvm-environment.md](../docs/55-uvm-environment.md)
- [56-verification-pattern-detail.md](../docs/56-verification-pattern-detail.md)
- [57-functional-coverage.md](../docs/57-functional-coverage.md)
- [58-code-coverage.md](../docs/58-code-coverage.md)
- [59-sva-assertion.md](../docs/59-sva-assertion.md)
- [60-formal-verification.md](../docs/60-formal-verification.md)
- [61-waveform-analysis.md](../docs/61-waveform-analysis.md)
- [62-failure-analysis.md](../docs/62-failure-analysis.md)
- [63-regression-management.md](../docs/63-regression-management.md)
- [64-reference-model-scoreboard.md](../docs/64-reference-model-scoreboard.md)
- [65-verification-waiver.md](../docs/65-verification-waiver.md)
- [66-verification-signoff.md](../docs/66-verification-signoff.md)
- [checker-correctness-contract.md](../docs/checker-correctness-contract.md)
- [counterexample-minimization-contract.md](../docs/counterexample-minimization-contract.md)
- [coverage-delta-analysis-contract.md](../docs/coverage-delta-analysis-contract.md)
- [defect-knowledge-regression-contract.md](../docs/defect-knowledge-regression-contract.md)
- [residual-transaction-drain-contract.md](../docs/residual-transaction-drain-contract.md)
- [stimulus-conformance-contract.md](../docs/stimulus-conformance-contract.md)
- [verification-evidence-integration-detail.md](../docs/verification-evidence-integration-detail.md)

**機械契約・試験資料**
- [tests/contracts/checker-correctness-reference.mjs](../tests/contracts/checker-correctness-reference.mjs)
- [tests/contracts/checker-correctness-vectors.json](../tests/contracts/checker-correctness-vectors.json)
- [tests/contracts/counterexample-minimization-reference.mjs](../tests/contracts/counterexample-minimization-reference.mjs)
- [tests/contracts/counterexample-minimization-vectors.json](../tests/contracts/counterexample-minimization-vectors.json)
- [tests/contracts/coverage-delta-analysis-reference.mjs](../tests/contracts/coverage-delta-analysis-reference.mjs)
- [tests/contracts/coverage-delta-analysis-vectors.json](../tests/contracts/coverage-delta-analysis-vectors.json)
- [tests/contracts/defect-knowledge-regression-reference.mjs](../tests/contracts/defect-knowledge-regression-reference.mjs)
- [tests/contracts/defect-knowledge-regression-vectors.json](../tests/contracts/defect-knowledge-regression-vectors.json)
- [tests/contracts/residual-transaction-drain-reference.mjs](../tests/contracts/residual-transaction-drain-reference.mjs)
- [tests/contracts/residual-transaction-drain-vectors.json](../tests/contracts/residual-transaction-drain-vectors.json)
- [tests/contracts/stimulus-conformance-reference.mjs](../tests/contracts/stimulus-conformance-reference.mjs)
- [tests/contracts/stimulus-conformance-vectors.json](../tests/contracts/stimulus-conformance-vectors.json)
- [tests/contracts/verification-domain-detail-cases.json](../tests/contracts/verification-domain-detail-cases.json)
- [tests/contracts/verification-evidence-oracles.json](../tests/contracts/verification-evidence-oracles.json)

### [#41](https://github.com/yn217/AEL--Semiconductor/issues/41) [詳細仕様] Workbench詳細画面：編集・グラフ・ダッシュボード・アクセシビリティ

**仕様・資料**
- [06-viewer-wireframes.md](../docs/06-viewer-wireframes.md)
- [23-workbench-visual-system.md](../docs/23-workbench-visual-system.md)
- [67-spec-editor.md](../docs/67-spec-editor.md)
- [68-pattern-editor.md](../docs/68-pattern-editor.md)
- [69-rtl-viewer.md](../docs/69-rtl-viewer.md)
- [70-multi-pane.md](../docs/70-multi-pane.md)
- [71-trace-graph.md](../docs/71-trace-graph.md)
- [72-coverage-dashboard.md](../docs/72-coverage-dashboard.md)
- [73-fsm-editor.md](../docs/73-fsm-editor.md)
- [74-transaction-timeline.md](../docs/74-transaction-timeline.md)
- [75-signal-dataflow.md](../docs/75-signal-dataflow.md)
- [76-review-comments.md](../docs/76-review-comments.md)
- [77-workspace-layout.md](../docs/77-workspace-layout.md)
- [78-accessibility.md](../docs/78-accessibility.md)
- [unified-workbench-contract.md](../docs/unified-workbench-contract.md)
- [workbench-ui-implementation-detail.md](../docs/workbench-ui-implementation-detail.md)
- [mockups/README.md](../docs/mockups/README.md)
- [mockups/workbench-ui/README.md](../docs/mockups/workbench-ui/README.md)

**機械契約・試験資料**
- [tests/contracts/workbench-detail-cases.json](../tests/contracts/workbench-detail-cases.json)

### [#42](https://github.com/yn217/AEL--Semiconductor/issues/42) [詳細仕様] 契約試験の実行基盤・独立Oracleと証跡公開

**仕様・資料**
- [contract-execution-manifest-contract.md](../docs/contract-execution-manifest-contract.md)
- [contract-harness-isolated-execution-contract.md](../docs/contract-harness-isolated-execution-contract.md)
- [contract-harness-preflight-reference.md](../docs/contract-harness-preflight-reference.md)
- [contract-independent-oracle-comparison.md](../docs/contract-independent-oracle-comparison.md)
- [contract-oracle-bit-comparison-detail.md](../docs/contract-oracle-bit-comparison-detail.md)
- [contract-oracle-clock-temporal-detail.md](../docs/contract-oracle-clock-temporal-detail.md)
- [contract-oracle-numeric-comparison-detail.md](../docs/contract-oracle-numeric-comparison-detail.md)
- [contract-runner-plan-validation-contract.md](../docs/contract-runner-plan-validation-contract.md)
- [contract-test-execution-evidence.md](../docs/contract-test-execution-evidence.md)
- [contract-test-harness-ci-contract.md](../docs/contract-test-harness-ci-contract.md)
- [oracle-event-execution-contract.md](../docs/oracle-event-execution-contract.md)
- [unified-test-oracle-contract.md](../docs/unified-test-oracle-contract.md)

**機械契約・試験資料**
- [schemas/contract-execution-manifest-candidate.schema.json](../contracts/schemas/contract-execution-manifest-candidate.schema.json)
- [schemas/contract-runner-plan-candidate.schema.json](../contracts/schemas/contract-runner-plan-candidate.schema.json)
- [schemas/fifo-oracle-vector-candidate.schema.json](../contracts/schemas/fifo-oracle-vector-candidate.schema.json)

### [#43](https://github.com/yn217/AEL--Semiconductor/issues/43) [詳細仕様] AI判断・質問・候補レビューの画面と境界

**仕様・資料**
- [ai-review-workbench-contract.md](../docs/ai-review-workbench-contract.md)


### [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) [詳細仕様] 開発運用と外部拡張：Plugin・EDA互換・履歴・エクスポート

**仕様・資料**
- [18-project-and-team-operation.md](../docs/18-project-and-team-operation.md)
- [93-eda-adapter.md](../docs/93-eda-adapter.md)
- [agent-implementation-playbook.md](../docs/agent-implementation-playbook.md)
- [continuous-consistency-audit-contract.md](../docs/continuous-consistency-audit-contract.md)
- [eda-compatibility-contract.md](../docs/eda-compatibility-contract.md)
- [operation-history-contract.md](../docs/operation-history-contract.md)
- [plugin-sdk-contract.md](../docs/plugin-sdk-contract.md)
- [project-worktree-contract.md](../docs/project-worktree-contract.md)
- [review-export-contract.md](../docs/review-export-contract.md)
- [template-ip-catalog-contract.md](../docs/template-ip-catalog-contract.md)

**機械契約・試験資料**
- [tests/contracts/check_review_export.mjs](../tests/contracts/check_review_export.mjs)
- [tests/contracts/continuous-consistency-audit-vectors.json](../tests/contracts/continuous-consistency-audit-vectors.json)
- [tests/contracts/review-export-vectors.json](../tests/contracts/review-export-vectors.json)

## 拡張候補の ID 索引（実装バックログへ昇格する前）

| ID | 候補仕様 | 主担当 |
|---|---|---|
| EXT-101 | [設計意図・判断](../docs/design-intent-rule-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) |
| EXT-102 | [禁止事項・不変条件](../docs/design-intent-rule-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) |
| EXT-103 | [仕様変更整合](../docs/spec-change-consistency-contract.md) | [#25](https://github.com/yn217/AEL--Semiconductor/issues/25) |
| EXT-104 | [仕様RTL意味比較](../docs/spec-rtl-semantic-comparison-contract.md) | [#31](https://github.com/yn217/AEL--Semiconductor/issues/31) |
| EXT-105 | [暗黙仕様](../docs/implicit-specification-gap-contract.md) | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) |
| EXT-106 | [IP間矛盾](../docs/ip-cross-consistency-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) |
| EXT-107 | [曖昧性](../docs/implicit-specification-gap-contract.md) | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) |
| EXT-108 | [半導体DSL](../docs/semiconductor-rule-dsl-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) |
| EXT-109 | [固有ルール](../docs/project-design-rule-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) |
| EXT-110 | [既存設計導入](../docs/legacy-design-onboarding-contract.md) | [#37](https://github.com/yn217/AEL--Semiconductor/issues/37) |
| EXT-111 | [Cycle契約](../docs/cycle-accurate-temporal-contract.md) | [#28](https://github.com/yn217/AEL--Semiconductor/issues/28) |
| EXT-112 | [信号有効条件](../docs/signal-validity-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) |
| EXT-113 | [Transactionライフサイクル](../docs/transaction-lifecycle-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) |
| EXT-114 | [Bit Mapping](../docs/bit-mapping-trace-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) |
| EXT-115 | [資源所有権](../docs/resource-ownership-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) |
| EXT-116 | [Backpressure](../docs/backpressure-propagation-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) |
| EXT-117 | [Deadlock/Livelock](../docs/deadlock-livelock-analysis-contract.md) | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) |
| EXT-118 | [構成差分](../docs/parameter-variant-exploration-contract.md) | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) |
| EXT-119 | [HW/FW整合](../docs/hw-fw-consistency-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) |
| EXT-120 | [IP再利用](../docs/ip-reuse-product-variant-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) |
| EXT-121 | [設計空間探索](../docs/architecture-design-space-exploration-contract.md) | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) |
| EXT-122 | [帯域Latency](../docs/performance-model-execution-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) |
| EXT-123 | [クロック電力物理契約](../docs/clock-power-physical-consistency-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) |
| EXT-124 | [ECO](../docs/eco-change-impact-contract.md) | [#25](https://github.com/yn217/AEL--Semiconductor/issues/25) |
| EXT-125 | [IP統合](../docs/ip-integration-review-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) |
| EXT-126 | [生成漏れ反証](../docs/verification-gap-refutation-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) |
| EXT-127 | [複数Cycle組合せ](../docs/multi-cycle-operation-exploration-contract.md) | [#28](https://github.com/yn217/AEL--Semiconductor/issues/28) |
| EXT-128 | [到達性](../docs/reachability-exclusion-contract.md) | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) |
| EXT-129 | [Checker正当性](../docs/checker-correctness-contract.md) | [#40](https://github.com/yn217/AEL--Semiconductor/issues/40) |
| EXT-130 | [実刺激一致](../docs/stimulus-conformance-contract.md) | [#40](https://github.com/yn217/AEL--Semiconductor/issues/40) |
| EXT-131 | [最小反例](../docs/counterexample-minimization-contract.md) | [#40](https://github.com/yn217/AEL--Semiconductor/issues/40) |
| EXT-132 | [不具合履歴](../docs/defect-knowledge-regression-contract.md) | [#40](https://github.com/yn217/AEL--Semiconductor/issues/40) |
| EXT-133 | [UVM/SVA変換](../docs/verification-code-generation-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) |
| EXT-134 | [Coverage差分](../docs/coverage-delta-analysis-contract.md) | [#40](https://github.com/yn217/AEL--Semiconductor/issues/40) |
| EXT-135 | [残留Transaction](../docs/residual-transaction-drain-contract.md) | [#40](https://github.com/yn217/AEL--Semiconductor/issues/40) |
| EXT-136 | [AIルール遵守](../docs/ai-change-gate-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) |
| EXT-137 | [作業前契約](../docs/ai-change-gate-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) |
| EXT-138 | [編集後強制検査](../docs/ai-change-gate-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) |
| EXT-139 | [独立解釈比較](../docs/independent-interpretation-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) |
| EXT-140 | [長時間復旧](../docs/long-running-agent-recovery-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) |
| EXT-141 | [AI競合](../docs/parallel-agent-conflict-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) |
| EXT-142 | [却下案管理](../docs/design-intent-rule-contract.md) | [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) |
| EXT-143 | [Context依存](../docs/context-dependency-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) |
| EXT-144 | [信頼性根拠](../docs/ai-evidence-reliability-contract.md) | [#34](https://github.com/yn217/AEL--Semiconductor/issues/34) |
| EXT-145 | [決定論的検査](../docs/deterministic-check-engine-contract.md) | [#21](https://github.com/yn217/AEL--Semiconductor/issues/21) |
| EXT-146 | [増分RTL解析](../docs/incremental-rtl-analysis-contract.md) | [#19](https://github.com/yn217/AEL--Semiconductor/issues/19) |
| EXT-147 | [Graph高速探索](../docs/graph-fast-search-contract.md) | [#19](https://github.com/yn217/AEL--Semiconductor/issues/19) |
| EXT-148 | [組合せ高速化](../docs/combination-fast-exploration-contract.md) | [#29](https://github.com/yn217/AEL--Semiconductor/issues/29) |
| EXT-149 | [Project Worktree](../docs/project-worktree-contract.md) | [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) |
| EXT-150 | [Plugin SDK](../docs/plugin-sdk-contract.md) | [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) |
| EXT-151 | [テンプレートIPカタログ](../docs/template-ip-catalog-contract.md) | [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) |
| EXT-152 | [EDA互換](../docs/eda-compatibility-contract.md) | [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) |
| EXT-153 | [レビュー出力](../docs/review-export-contract.md) | [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) |
| EXT-154 | [操作履歴](../docs/operation-history-contract.md) | [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) |
| EXT-155 | [自動整合監査](../docs/continuous-consistency-audit-contract.md) | [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) |
| EXT-156 | [AI判断・レビューGUI](../docs/ai-review-workbench-contract.md) | [#43](https://github.com/yn217/AEL--Semiconductor/issues/43) |
| EXT-157 | [サブスクリプションAI連携](../docs/ai-review-workbench-contract.md) | [#43](https://github.com/yn217/AEL--Semiconductor/issues/43) |
| EXT-158 | [AI質問・回答管理](../docs/ai-review-workbench-contract.md) | [#43](https://github.com/yn217/AEL--Semiconductor/issues/43) |
| EXT-159 | [複数AI判断比較](../docs/ai-review-workbench-contract.md) | [#43](https://github.com/yn217/AEL--Semiconductor/issues/43) |
| EXT-160 | [AI判断結果の鮮度・再評価](../docs/ai-review-workbench-contract.md) | [#43](https://github.com/yn217/AEL--Semiconductor/issues/43) |

## 評価用IP仕様・補足資料

| ファイル | 主担当 |
|---|---|
| [README.md](../README.md) | [#13](https://github.com/yn217/AEL--Semiconductor/issues/13) |
| [AGENTS.md](../AGENTS.md) | [#44](https://github.com/yn217/AEL--Semiconductor/issues/44) |
| [evidence/browser/README.md](../evidence/browser/README.md) | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) |
| [evidence/core/README.md](../evidence/core/README.md) | [#13](https://github.com/yn217/AEL--Semiconductor/issues/13) |
| [examples/analysis_fixture/README.md](../examples/analysis_fixture/README.md) | [#32](https://github.com/yn217/AEL--Semiconductor/issues/32) |
| [examples/async_fifo/specs/async_fifo.md](../examples/async_fifo/specs/async_fifo.md) | [#33](https://github.com/yn217/AEL--Semiconductor/issues/33) |
| [examples/axi_write_arbiter/specs/axi_write_arbiter.md](../examples/axi_write_arbiter/specs/axi_write_arbiter.md) | [#33](https://github.com/yn217/AEL--Semiconductor/issues/33) |
| [examples/l2_mshr/specs/l2_mshr.md](../examples/l2_mshr/specs/l2_mshr.md) | [#36](https://github.com/yn217/AEL--Semiconductor/issues/36) |
| [examples/noc_credit/specs/noc_credit.md](../examples/noc_credit/specs/noc_credit.md) | [#36](https://github.com/yn217/AEL--Semiconductor/issues/36) |
| [examples/sync_fifo/README.md](../examples/sync_fifo/README.md) | [#22](https://github.com/yn217/AEL--Semiconductor/issues/22) |
| [examples/sync_fifo/specs/fifo.md](../examples/sync_fifo/specs/fifo.md) | [#22](https://github.com/yn217/AEL--Semiconductor/issues/22) |
| [docs/benchmarks/browser-approved-scale-2026-12-17.json](../docs/benchmarks/browser-approved-scale-2026-12-17.json) | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) |
| [docs/benchmarks/browser-interactive-scale-2026-12-17.json](../docs/benchmarks/browser-interactive-scale-2026-12-17.json) | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) |
| [docs/benchmarks/browser-scale-preview-2026-12-17.json](../docs/benchmarks/browser-scale-preview-2026-12-17.json) | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) |
| [docs/benchmarks/browser-startup-scale-2026-12-17.json](../docs/benchmarks/browser-startup-scale-2026-12-17.json) | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) |
| [docs/benchmarks/core-1000-bundled-2026-12-17.json](../docs/benchmarks/core-1000-bundled-2026-12-17.json) | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) |
| [docs/benchmarks/core-baseline-2026-12-17.json](../docs/benchmarks/core-baseline-2026-12-17.json) | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) |
| [docs/benchmarks/core-p0-2026-12-18.json](../docs/benchmarks/core-p0-2026-12-18.json) | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) |
| [docs/benchmarks/core-p0-inline-2026-12-18.json](../docs/benchmarks/core-p0-inline-2026-12-18.json) | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) |
| [docs/benchmarks/rtl-plan-synthetic.json](../docs/benchmarks/rtl-plan-synthetic.json) | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) |
| [docs/benchmarks/source-open-http-2026-12-17.json](../docs/benchmarks/source-open-http-2026-12-17.json) | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) |
| [docs/benchmarks/viewer-open-2026-12-16.json](../docs/benchmarks/viewer-open-2026-12-16.json) | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) |
| [docs/benchmarks/viewer-windows-2026-12-16.json](../docs/benchmarks/viewer-windows-2026-12-16.json) | [#30](https://github.com/yn217/AEL--Semiconductor/issues/30) |
| [docs/readiness-blob-inventory.json](../docs/readiness-blob-inventory.json) | [#13](https://github.com/yn217/AEL--Semiconductor/issues/13) |
| [docs/readiness-detail-obligations.json](../docs/readiness-detail-obligations.json) | [#13](https://github.com/yn217/AEL--Semiconductor/issues/13) |
| [docs/readiness-trace-matrix.json](../docs/readiness-trace-matrix.json) | [#13](https://github.com/yn217/AEL--Semiconductor/issues/13) |
