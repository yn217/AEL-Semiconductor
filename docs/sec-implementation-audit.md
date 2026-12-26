# SEC 実装照合

調査基準 HEAD `976b1cf`。静的な入口と試験参照の棚卸しです。
試験ファイルの存在は合格を意味しません。要求単位の受入確認は未実施です。
詳細な過去の調査と受入条件は #634〜642、#598〜633 を参照してください。

## SEC-001

状態: PARTIAL / 受入未確認

- `source_inventory.py` — LongLine:L26, IndexedLines:L44, units:L154, marker:L300, mark:L322, build:L328, InventoryPages:L345, build_paged:L374。試験参照: `tests/test_inventory_scale.py`, `tests/test_source_inventory.py`, `tests/test_source_queue.py`
- `document_source.py` — file_hash:L15, verified_hashes:L26, extract:L67, plan:L124, publish:L150, main:L186。試験参照: `tests/test_document_source.py`

残確認: 全形式の中断・再開と原本サイズ上限の受入実測は未確認。

## SEC-002

状態: PARTIAL / 受入未確認

- `document_structure.py` — StaleSource:L41, DecompositionCancelled:L45, Builder:L54, normalize:L80, UnitStore:L884, atomic_write:L908, check_coverage:L955, elements_at:L1002, link_table_continuations:L1014, decompose:L1028, main:L1110。試験参照: `tests/test_document_structure.py`, `tests/test_source_coverage_build.py`
- `source_inventory.py` — LongLine:L26, IndexedLines:L44, units:L154, marker:L300, mark:L322, build:L328, InventoryPages:L345, build_paged:L374。試験参照: `tests/test_inventory_scale.py`, `tests/test_source_inventory.py`, `tests/test_source_queue.py`

残確認: 全形式の図表・脚注・未認識領域の抽出精度は未確認。

## SEC-003

状態: PARTIAL / 受入未確認

- `source_identity.py` — Conflict:L47, normalize_text:L51, hash_text:L55, element:L61, manifest_digest:L78, match_revisions:L116, check_mapping:L302, summarize:L317, measure:L325, peak_rss_bytes:L338, score:L367, SourceLedger:L381。試験参照: `tests/test_atomic_workbench.py`, `tests/test_source_coverage_build.py`, `tests/test_source_identity.py`
- `source_diff.py` — git:L30, resolve_commit:L41, open_old_source:L108, physical_lines:L129, alignment:L141, change_neighbors:L262, source_columns:L283, compare:L299。試験参照: `tests/test_diff_concurrency.py`, `tests/test_source_diff.py`

残確認: 移動・分割・統合時の曖昧対応と承認継承の受入は未確認。

## SEC-004

状態: PARTIAL / 受入未確認

- `source_coverage_ledger.py` — ratio:L33, validate_scope:L40, current_view:L110, aggregate:L135, find_unprocessed:L191, axis_counts:L225, filter_items:L239, validate_result:L249。試験参照: `tests/test_source_coverage_build.py`, `tests/test_source_coverage_ledger.py`, `tests/test_source_coverage_store.py`
- `source_coverage_store.py` — Conflict:L41, workbench_page:L45, SourceCoverageStore:L85, main:L305。試験参照: `tests/test_atomic_workbench.py`, `tests/test_source_coverage_store.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-005

状態: PARTIAL / 受入未確認

- `extraction_perspectives.py` — common_library:L103, validate_library:L137, active_perspectives:L172, library_digest:L176, add_perspective:L182, change_perspective:L196, disable_perspective:L214, stale_results:L226, expected_count:L239, obligation_key:L245, iter_obligations:L249, page_obligations:L270。試験参照: `tests/test_extraction_perspectives.py`, `tests/test_negative_decision.py`, `tests/test_pass_workbench.py`, `tests/test_perspective_binding.py`, `tests/test_perspective_workbench.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-006

状態: PARTIAL / 受入未確認

- `ip_perspective_packs.py` — load_packs:L21, validate_packs:L32, question_digest:L72, resolve_perspectives:L81, effective_kinds:L96, packs_for_scope:L103, scope_issues:L108, scope_plan:L137, validate_manifest:L174, save_manifest:L198, load_manifest:L205, scope_tree:L213。試験参照: `tests/test_ip_perspective_packs.py`, `tests/test_ip_perspective_view.py`, `tests/test_pass_workbench.py`, `tests/test_planner_workbench.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-007

状態: PARTIAL / 受入未確認

- `requirement_atoms.py` — validate_draft:L23, check_relations:L154, canonical:L210, obligation_formula:L246, check_equivalence:L251, check_group:L275, mark_stale:L359, merge_redecomposition:L370, filter_findings:L386。試験参照: `tests/test_requirement_atoms.py`, `tests/test_requirement_atoms_ext.py`
- `atomic_workbench.py` — prepare:L12, list_runs:L40, workbench_page:L54, current_binding:L75, decide_bound:L96, revise_bound:L114, main:L162。試験参照: `tests/test_atomic_workbench.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-008

状態: PARTIAL / 受入未確認

- `requirement_origin.py` — priority_issues:L44, derivation_state:L53, derived_issues:L72, candidate_issues:L102, change_origin:L150, use_issues:L157, analysis_label:L185, stale_ids:L190, finding_issues:L212, transition_issues:L235, advance:L256, filter_candidates:L278。試験参照: `tests/test_requirement_origin.py`
- `negative_decision.py` — decision_issues:L36, decision_diagnostics:L97, evaluate_condition:L110, applicability_issues:L142, search_trace_status:L155, search_outcome:L165, missing_description_status:L172, to_obligation_result:L199, open_state_result:L217, is_stale:L228, review_packet:L234, review_obligation:L240。試験参照: `tests/test_negative_decision.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-009

状態: PARTIAL / 受入未確認

- `ai_task_planner.py` — pass_predicate:L11, PlanConflict:L23, canonical:L27, digest:L31, obligation_key:L39, resolve_boundaries:L188, plan_tasks:L461, check_assignment:L496, resplit_task:L546, mark_stale:L598, save_plan:L610, load_plan:L640。試験参照: `tests/test_ai_session_exchange.py`, `tests/test_ai_task_planner.py`, `tests/test_pass_workbench.py`, `tests/test_token_budget.py`
- `planner_workbench.py` — readonly:L32, source_metadata:L36, obligations:L98, make_plan:L129, persist:L247, save_stats:L281, stats:L287, completed_results:L293, workbench_page:L321, edit_shard:L391, budget_preview:L447, revise:L492。試験参照: `tests/test_pass_workbench.py`, `tests/test_planner_workbench.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-010

状態: PARTIAL / 受入未確認

- `planner_budget.py` — settings:L14, planner_options:L49, workload:L60, attach:L69, PolicyStore:L107, main:L216。試験参照: `tests/test_planner_budget.py`
- `token_budget.py` — estimate_tokens:L29, validate_profile:L45, profile_digest:L69, effective_profile:L75, build_manifest:L97, split_units:L154, SizePolicy:L177, plan_manifest:L220, rebuild_manifest:L234, record_actual:L254, calibrate:L274, approve_correction:L314。試験参照: `tests/test_token_budget.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-011

状態: PARTIAL / 受入未確認

- `run_ledger.py` — LedgerError:L70, digest_of:L74, RunLedger:L78。試験参照: `tests/test_compare_workbench.py`, `tests/test_evidence_workbench.py`, `tests/test_negative_workbench.py`, `tests/test_output_completeness.py`, `tests/test_pass_workbench.py`
- `run_workbench.py` — key:L12, load:L17, open_shard:L35, page:L80, action:L118, locator_ref:L343, structured_manifest:L347, structured_output:L374, output_manifest:L447, inspect_output:L463, resolve_output:L510, package:L541。試験参照: `tests/test_compare_workbench.py`, `tests/test_run_workbench.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-012

状態: PARTIAL / 受入未確認

- `output_completeness.py` — obligation_key:L29, check_output:L65, key_id:L165, summarize:L169, semantic_candidates:L185, resolve_diagnostic:L241, requeue_policy:L264, plan_requeue_set:L275, finish_from_model_result:L302, safe_check_output:L308。試験参照: `tests/test_output_completeness.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-013

状態: PARTIAL / 受入未確認

- `ai_structured_output.py` — Policy:L25, Reject:L33, parse_strict:L63, field_state:L115, check_ast:L163, check_obligation:L263, canonical:L343, ingest:L353, convert_json_array:L464, strip_code_fence:L477。試験参照: `tests/test_ai_structured_output.py`, `tests/test_ai_structured_output_store.py`
- `ai_structured_output_store.py` — sha256:L21, schema_digest:L27, CapabilityProfile:L34, normalize_output:L44, plan_restructure:L90, UnknownVersion:L102, ArtifactStore:L106, commit_transaction:L195, handoff:L212, peak_rss_bytes:L235, environment:L264, measure_ingest:L269。試験参照: `tests/test_ai_structured_output_store.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-014

状態: PARTIAL / 受入未確認

- `evidence_workbench.py` — projection:L13, evaluate:L90, action:L149。試験参照: `tests/test_evidence_workbench.py`
- `source_evidence_links.py` — normalize:L22, find_occurrences:L27, inspect_link:L154, review_obligations:L257, build_ledger:L284, mark_stale:L414。試験参照: `tests/test_source_evidence_links.py`, `tests/test_source_evidence_locators.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-015

状態: PARTIAL / 受入未確認

- `negative_workbench.py` — context:L17, evaluate:L53, action:L208。試験参照: `tests/test_negative_workbench.py`
- `negative_decision.py` — decision_issues:L36, decision_diagnostics:L97, evaluate_condition:L110, applicability_issues:L142, search_trace_status:L155, search_outcome:L165, missing_description_status:L172, to_obligation_result:L199, open_state_result:L217, is_stale:L228, review_packet:L234, review_obligation:L240。試験参照: `tests/test_negative_decision.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-016

状態: PARTIAL / 受入未確認

- `pass_workbench.py` — validate_passes:L22, make_policy:L41, recover_set_digest:L67, plan_path:L78, activate:L93, pass_info:L130, blind_package:L134, action:L171, require_prepared:L298, main:L309。試験参照: `tests/test_compare_workbench.py`, `tests/test_pass_workbench.py`
- `analysis_pass.py` — IsolationError:L21, build_package:L29, check_access:L52, independence_record:L64, Pass:L79, expected_obligations:L109, obligation_pass_count:L114, plan_passes:L122, prepare_pass:L147, record_attempt:L159, reclassify_if_contaminated:L164, resume:L172。試験参照: `tests/test_analysis_pass.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-017

状態: PARTIAL / 受入未確認

- `interpretation_compare.py` — validate_record:L13, compare_lanes:L71。試験参照: `tests/test_interpretation_compare.py`
- `extraction_compare.py` — Unsupported:L24, check_guards:L96, common_guard_conflict:L125, compare_pair:L141, compare_one_to_many:L181, build_scope:L206, find_candidates:L221, comparison_state:L253, metrics:L257。試験参照: `tests/test_extraction_compare.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-018

状態: PARTIAL / 受入未確認

- `review_workbench.py` — create_plan:L20, prepare_input:L44, action:L71, record_result:L190, transition:L219。試験参照: `tests/test_review_workbench.py`
- `gap_workbench.py` — review_counts:L42, available_actions:L81, archived_gaps:L103, GapEvaluation:L128, evaluate_basis:L169, DownstreamIndex:L173, downstream:L201, view:L275, submit:L324。試験参照: `tests/test_gap_downstream.py`, `tests/test_gap_workbench.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-019

状態: PARTIAL / 受入未確認

- `reference_workbench.py` — scope_binding:L13, candidate_sections:L18, implicit_candidates:L35, apply_publication:L43, inventory:L83, action:L159。試験参照: `tests/test_coverage_dashboard_projection.py`, `tests/test_human_review_store.py`, `tests/test_reference_workbench.py`
- `reference_resolution.py` — extract_references:L38, build_index:L57, resolve:L68, make_edge:L102, validate_edge:L116, update_edge:L133, trace:L145, coverage:L180, mark_stale:L204。試験参照: `tests/test_reference_resolution.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-020

状態: PARTIAL / 受入未確認

- `semantic_graph_workbench.py` — load_version:L14, review_delta:L43, edge_at:L116, exploration:L124, from_drafts:L196, atom_candidates:L246, rebase:L264, action:L320。試験参照: `tests/test_semantic_graph_workbench.py`
- `semantic_graph.py` — node_key:L44, build:L61, index:L118, obligations:L131, run_patterns:L197, rates:L329, mark_stale:L339。試験参照: `tests/test_semantic_graph.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-021

状態: PARTIAL / 受入未確認

- `combination_workbench.py` — ensure_output_index:L18, bound_evidence:L61, prepare:L78, resource_set:L175, graph_groups:L192, current_graph_digest:L228, action:L240。試験参照: `tests/test_combination_workbench.py`
- `condition_combination.py` — digest:L15, int_range:L19, numeric_boundary_values:L23, occupancy_candidates:L32, domain_values:L36, total_count:L49, row_at:L56, exhaustive_chunk:L68, pairwise:L78, covering_array:L112, symbolic_regions:L152, evaluate:L224。試験参照: `tests/test_condition_combination.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-022

状態: PARTIAL / 受入未確認

- `sequence_workbench.py` — prepare:L16, indexes:L94, evaluate:L104, action:L191。試験参照: `tests/test_sequence_workbench.py`
- `sequence_plan.py` — event_ids:L11, event:L17, boundary_offsets:L27, Plan:L31。試験参照: `tests/test_sequence_workbench.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-023

状態: PARTIAL / 受入未確認

- `formal_workbench.py` — prepare:L15, execute:L73, interpretation:L115, execute_static_batch:L125, action:L170。試験参照: `tests/test_formal_solver.py`, `tests/test_formal_workbench.py`
- `formal_solver.py` — Unsupported:L8, digest:L12, type_key:L16, Compiler:L38, solve:L294。試験参照: `tests/test_formal_solver.py`, `tests/test_formal_workbench.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-024

状態: PARTIAL / 受入未確認

- `finding_workbench.py` — search_manifest:L18, upstream:L44, restore:L116, source_changed:L122, action:L135。試験参照: `tests/test_finding_workbench.py`
- `implicit_gap.py` — classify:L21, register:L56。試験参照: `tests/test_implicit_gap.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-025

状態: PARTIAL / 受入未確認

- `coverage_workbench.py` — open_db:L18, refresh_entries:L92, action:L174。試験参照: `tests/test_completion_workbench.py`, `tests/test_coverage_dashboard_projection.py`, `tests/test_coverage_workbench.py`, `tests/test_human_review_store.py`, `tests/test_retry_workbench.py`
- `coverage_sources.py` — member:L26, open_store:L39, graph_version:L47, describe:L59, specialized:L137, shard_source:L353。試験参照: `tests/test_coverage_workbench.py`

残確認: 階層 union と大規模差分集計の実データ照合は未確認。

## SEC-026

状態: PARTIAL / 受入未確認

- `completion_workbench.py` — gid:L37, number:L41, db_open:L45, file_digest:L65, policy_body:L73, metric_gate:L120, exploration_bound:L178, formal_quality:L218, fingerprints:L250, output_checks:L268, evaluate_current:L333, human:L441。試験参照: `tests/test_completion_workbench.py`
- `completion_gate.py` — stage_gates:L37, set_digest:L70, snapshot_digest:L75, gate_deps:L80, topological_order:L88, validate_policy:L109, evaluate_gate:L152, evaluate:L254, overall_status:L291, build_manifest:L308, save_manifest:L322。試験参照: `tests/test_completion_gate.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-027

状態: PARTIAL / 受入未確認

- `retry_workbench.py` — open_db:L45, ledger_open:L63, event:L71, get_job:L75, get_policy:L85, policy_body:L92, human:L109, current_evaluation:L113, plan_batch:L127, obligation_id:L237, ensure_ledger:L241, attempts:L259。試験参照: `tests/test_retry_workbench.py`
- `requeue_scheduler.py` — digest:L36, remaining_sets:L40, validate_policy:L47, plan_requeue:L53, check_partition:L102, handoff_package:L113, RequeueLedger:L124。試験参照: `tests/test_requeue_scheduler.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-028

状態: PARTIAL / 受入未確認

- `change_workbench.py` — db_open:L33, readonly:L60, identity_rows:L70, stamp:L98, classify:L103, correspond:L118, old_scope:L170, graph_version:L185, graph_file:L198, event:L202, load_plan:L206, fresh:L213。試験参照: `tests/test_change_workbench.py`
- `change_impact.py` — review_action:L8, compare:L30, eco_report:L192, page:L212。試験参照: `tests/test_change_impact.py`, `tests/test_change_impact_spec_delta.py`, `tests/test_deterministic_impact.py`, `tests/test_eco_report.py`, `tests/test_requirement_identity_revision.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-029

状態: PARTIAL / 受入未確認

- `evaluation_workbench.py` — mid:L33, ratio:L37, index:L45, dataset_body:L56, score:L86, db_open:L181, human:L196, load:L200, put:L207, check_partition:L214, run_body:L222, candidates:L272。試験参照: `tests/test_evaluation_workbench.py`
- `ai_quality_eval.py` — role_recall:L9, precision:L14, duplicates:L19, span_iou:L23, hallucinated_ids:L30, false_alarm_rate:L34, leaked_gold:L38, remaining:L42, run_status:L46, compare_runs:L52, evaluate:L59。試験参照: `tests/test_ai_quality_eval.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-030

状態: PARTIAL / 受入未確認

- `golden_workbench.py` — db_open:L16, human:L31, event:L35, get:L39, validate:L48, generate:L77, annotation_diff:L113, authorize:L127, check_splits:L141, action:L151。試験参照: `tests/test_golden_workbench.py`
- `golden_dataset.py` — digest:L22, validate_manifest:L26, public_package:L46, check_public_package:L50, can_view_holdout:L54, fifo_write_oracle:L58。試験参照: `tests/test_golden_dataset.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-031

状態: PARTIAL / 受入未確認

- `mutation_workbench.py` — db_open:L14, event:L32, source:L36, load_plan:L58, reconstruct:L65, action:L79。試験参照: `tests/test_mutation_workbench.py`
- `structured_mutation.py` — registry:L39, replacement:L44, mutate:L78, chain:L122。試験参照: `tests/test_mutation_workbench.py`

残確認: 元 Issue の受入条件と実行証跡の照合が必要。

## SEC-032

状態: PARTIAL / 受入未確認

- `coverage_dashboard.py` — readonly:L11, overview:L21, selected:L45, matrix:L58, page:L84, gates:L113。試験参照: `tests/test_coverage_dashboard_projection.py`
- `coverage_report.py` — measurements:L13, report:L28, map_split_to_obligations:L189, map_interface_candidates_to_obligations:L206, map_memory_cells_to_obligations:L217, map_interrupt_candidates_to_obligations:L233, map_power_candidates_to_obligations:L246, map_ordering_candidates_to_obligations:L253, known_obligation_ids:L260, map_arbitration_candidates_to_obligations:L268, map_dft_candidates_to_obligations:L277, map_soc_candidates_to_obligations:L286。試験参照: `tests/test_address_space_exploration.py`, `tests/test_arbitration_contract_exploration.py`, `tests/test_chiplet_contract_exploration.py`, `tests/test_clock_reset_domain_exploration.py`, `tests/test_coherency_contract_exploration.py`

残確認: 階層比較、保存ビュー、全証跡遷移と AI 品質タブが未実装。

## SEC-033

状態: PARTIAL / 受入未確認

- `source_map_projection.py` — index:L16, page:L46。試験参照: `tests/test_source_map_projection.py`
- `source_coverage_map.py` — page_matrix:L22, to_viewport:L39, from_viewport:L44, bbox_to_viewport:L51, classify:L56, worst:L93, aggregate:L100, check_snapshot:L113, summarize_obligations:L121。試験参照: `tests/test_source_coverage_map.py`

残確認: PDF/DOCX 原本 overlay と全レイヤーの実データ接続が未実装。

## SEC-034

状態: PARTIAL / 受入未確認

- `human_review_store.py` — policy:L14, store:L24, obligation:L38, replay:L57, read_page:L72, decide:L98。試験参照: `tests/test_human_review_store.py`
- `human_review.py` — ReviewError:L20, VersionConflict:L24, Obligation:L29, make_obligation:L60, expected_set:L69, queue:L80, apply_decision:L93, mark_revision:L147, close_with_commit_only:L155, group_candidates:L163, bulk_ineligible:L172, BulkPreview:L187。試験参照: `tests/test_human_review.py`

残確認: 本人認証、バルク操作、Gate 連携が未実装。

## SEC-035

状態: PARTIAL / 受入未確認

- `ai_session_exchange.py` — profiles:L11, path_for:L22, export:L28, read_result:L44。試験参照: `tests/test_ai_session_exchange.py`
- `run_workbench.py` — key:L12, load:L17, open_shard:L35, page:L80, action:L118, locator_ref:L343, structured_manifest:L347, structured_output:L374, output_manifest:L447, inspect_output:L463, resolve_output:L510, package:L541。試験参照: `tests/test_compare_workbench.py`, `tests/test_run_workbench.py`

残確認: CLI 自動実行、OS 隔離と利用制限の実機確認が未実施。

## SEC-036

状態: PARTIAL / 受入未確認

- `sec036_benchmark.py` — expected_status:L18, run:L22。試験参照: `tests/test_sec036_benchmark.py`
- `performance_scale.py` — build_measurement:L21, group_by_condition:L48, save_measurement_report:L59, limit_basis:L85, check_transfer:L90, product_size:L108, combination_page:L117, resource_decision:L135, apply_limit:L147, index_digest:L155, incremental_index_check:L160, check_measurement_set:L167。試験参照: `tests/test_performance_scale.py`, `tests/test_performance_scale_wiring.py`

残確認: 合成索引ベンチ以外の実原本・UI・RSS・p95 は未測定。
