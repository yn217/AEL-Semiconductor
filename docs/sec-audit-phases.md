# SEC 実装照合の入口と残確認

調査基準 `645ff31`。静的照合です。
試験ファイルの参照は実行成功の証明ではありません。各要求の受入証跡は対応 Issue を参照してください。

## #634 · SEC-001〜004

### SEC-001

- `source_inventory.py` · LongLine:L26, IndexedLines:L44, units:L154, marker:L300, mark:L322, build:L328, InventoryPages:L345, build_paged:L374
  - 直接参照試験 · `tests/test_inventory_scale.py`, `tests/test_source_inventory.py`, `tests/test_source_queue.py`
- `document_source.py` · file_hash:L15, verified_hashes:L26, document_units:L67, extract:L104, plan:L139, publish:L165, main:L201
  - 直接参照試験 · `tests/test_document_source.py`

残確認 · 全形式の中断・再開と原本サイズ上限の受入実測は未確認。

### SEC-002

- `document_structure.py` · StaleSource:L40, DecompositionCancelled:L44, Builder:L53, normalize:L79, UnitStore:L895, atomic_write:L919, check_coverage:L966, elements_at:L1013, link_table_continuations:L1025, decompose:L1039, main:L1122
  - 直接参照試験 · `tests/test_document_structure.py`, `tests/test_perspective_image_evidence.py`, `tests/test_source_anchor_bridge.py`, `tests/test_source_coverage_browser.py`, `tests/test_source_coverage_build.py`
- `source_inventory.py` · LongLine:L26, IndexedLines:L44, units:L154, marker:L300, mark:L322, build:L328, InventoryPages:L345, build_paged:L374
  - 直接参照試験 · `tests/test_inventory_scale.py`, `tests/test_source_inventory.py`, `tests/test_source_queue.py`

残確認 · 全形式の図表・脚注・未認識領域の抽出精度は未確認。

### SEC-003

- `source_identity.py` · Conflict:L63, normalize_text:L67, hash_text:L71, element:L77, bind_lineage:L94, manifest_digest:L98, match_revisions:L136, check_mapping:L322, summarize:L337, measure:L345, peak_rss_bytes:L358, score:L387, group_plan:L401, SourceLedger:L450
  - 直接参照試験 · `tests/test_atomic_workbench.py`, `tests/test_perspective_image_evidence.py`, `tests/test_source_anchor_bridge.py`, `tests/test_source_coverage_browser.py`, `tests/test_source_coverage_build.py`, `tests/test_source_identity.py`, `tests/test_source_identity_browser.py`, `tests/test_source_identity_view.py`
- `source_diff.py` · git:L30, resolve_commit:L41, open_old_source:L108, physical_lines:L129, alignment:L141, change_neighbors:L262, source_columns:L283, compare:L299
  - 直接参照試験 · `tests/test_diff_concurrency.py`, `tests/test_source_diff.py`

残確認 · 移動・分割・統合時の曖昧対応と承認継承の受入は未確認。

### SEC-004

- `source_coverage_ledger.py` · ratio:L33, validate_scope:L40, current_view:L110, aggregate:L135, find_unprocessed:L191, axis_counts:L225, filter_items:L239, validate_result:L249
  - 直接参照試験 · `tests/test_source_coverage_build.py`, `tests/test_source_coverage_ledger.py`, `tests/test_source_coverage_store.py`
- `source_coverage_store.py` · Conflict:L41, workbench_page:L45, SourceCoverageStore:L85, main:L305
  - 直接参照試験 · `tests/test_atomic_workbench.py`, `tests/test_perspective_requeue.py`, `tests/test_source_coverage_browser.py`, `tests/test_source_coverage_store.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

## #635 · SEC-005〜008

### SEC-005

- `extraction_perspectives.py` · common_library:L103, validate_library:L137, active_perspectives:L172, library_digest:L176, add_perspective:L182, change_perspective:L196, disable_perspective:L214, stale_results:L226, expected_count:L239, obligation_key:L245, iter_obligations:L249, page_obligations:L270, unprocessed_obligations:L275, check_results:L335, summarize:L388, filtered_summary:L435, render_denominator_panel:L484
  - 直接参照試験 · `tests/test_extraction_perspectives.py`, `tests/test_ip_perspective_view.py`, `tests/test_negative_decision.py`, `tests/test_pass_workbench.py`, `tests/test_perspective_binding.py`, `tests/test_perspective_image_evidence.py`, `tests/test_perspective_requeue.py`, `tests/test_perspective_workbench.py`, `tests/test_planner_workbench.py`, `tests/test_source_coverage_browser.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-006

- `ip_perspective_packs.py` · load_packs:L21, validate_packs:L32, question_digest:L72, resolve_perspectives:L81, effective_kinds:L96, packs_for_scope:L103, scope_issues:L108, scope_plan:L137, validate_manifest:L174, save_manifest:L198, load_manifest:L205, scope_tree:L213, pack_digest:L222, PackHistory:L226, obligation_count:L280, requirement_count:L289, iter_obligations:L294, summarize:L302, classify_result:L326, change_preview:L334
  - 直接参照試験 · `tests/test_ip_perspective_packs.py`, `tests/test_ip_perspective_view.py`, `tests/test_pass_workbench.py`, `tests/test_planner_workbench.py`, `tests/test_source_coverage_browser.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-007

- `requirement_atoms.py` · validate_draft:L23, check_relations:L154, canonical:L210, obligation_formula:L246, check_equivalence:L251, check_group:L275, mark_stale:L359, merge_redecomposition:L370, filter_findings:L386
  - 直接参照試験 · `tests/test_requirement_atoms.py`, `tests/test_requirement_atoms_ext.py`
- `atomic_workbench.py` · prepare:L12, list_runs:L40, workbench_page:L54, current_binding:L75, decide_bound:L96, revise_bound:L114, main:L162
  - 直接参照試験 · `tests/test_atomic_workbench.py`, `tests/test_source_coverage_browser.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-008

- `requirement_origin.py` · priority_issues:L44, derivation_state:L53, derived_issues:L72, candidate_issues:L102, change_origin:L150, use_issues:L157, analysis_label:L185, stale_ids:L190, finding_issues:L212, transition_issues:L235, advance:L256, filter_candidates:L278
  - 直接参照試験 · `tests/test_requirement_origin.py`
- `negative_decision.py` · decision_issues:L36, decision_diagnostics:L97, evaluate_condition:L110, applicability_issues:L142, search_trace_status:L155, search_outcome:L165, missing_description_status:L172, to_obligation_result:L199, open_state_result:L217, is_stale:L228, review_packet:L234, review_obligation:L240, compare_review:L245, transition:L254, rediscover_requirement:L264, coverage:L275
  - 直接参照試験 · `tests/test_negative_decision.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

## #636 · SEC-009〜013

### SEC-009

- `ai_task_planner.py` · pass_predicate:L11, PlanConflict:L23, canonical:L27, digest:L31, obligation_key:L39, resolve_boundaries:L188, plan_tasks:L461, check_assignment:L496, resplit_task:L546, mark_stale:L598, save_plan:L610, load_plan:L640
  - 直接参照試験 · `tests/test_ai_session_exchange.py`, `tests/test_ai_task_planner.py`, `tests/test_pass_workbench.py`, `tests/test_token_budget.py`
- `planner_workbench.py` · readonly:L32, source_metadata:L36, obligations:L98, make_plan:L129, persist:L249, save_stats:L283, stats:L289, completed_results:L295, workbench_page:L326, edit_shard:L414, budget_preview:L470, revise:L515, main:L562
  - 直接参照試験 · `tests/test_pass_workbench.py`, `tests/test_perspective_requeue.py`, `tests/test_planner_workbench.py`, `tests/test_source_coverage_browser.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-010

- `planner_budget.py` · settings:L14, planner_options:L49, workload:L60, attach:L69, PolicyStore:L107, main:L216
  - 直接参照試験 · `tests/test_planner_budget.py`
- `token_budget.py` · estimate_tokens:L29, validate_profile:L45, profile_digest:L69, effective_profile:L75, build_manifest:L97, split_units:L154, SizePolicy:L177, plan_manifest:L220, rebuild_manifest:L234, record_actual:L254, calibrate:L274, approve_correction:L314, WorkloadPolicies:L320, RunStats:L371, comparison_table:L409, request_resplit:L422, resplit_in_planner:L430, planner_settings:L435, BudgetStop:L444, BudgetStore:L448, RunGuard:L536
  - 直接参照試験 · `tests/test_token_budget.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-011

- `run_ledger.py` · LedgerError:L70, digest_of:L74, RunLedger:L78
  - 直接参照試験 · `tests/test_compare_workbench.py`, `tests/test_evidence_workbench.py`, `tests/test_negative_workbench.py`, `tests/test_output_completeness.py`, `tests/test_pass_workbench.py`, `tests/test_run_ledger.py`, `tests/test_run_workbench.py`
- `run_workbench.py` · key:L12, load:L17, open_shard:L35, page:L80, action:L118, locator_ref:L343, structured_manifest:L347, structured_output:L374, output_manifest:L447, inspect_output:L463, resolve_output:L510, package:L541
  - 直接参照試験 · `tests/test_compare_workbench.py`, `tests/test_run_workbench.py`, `tests/test_source_coverage_browser.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-012

- `output_completeness.py` · obligation_key:L29, check_output:L65, key_id:L165, summarize:L169, semantic_candidates:L185, resolve_diagnostic:L241, requeue_policy:L264, plan_requeue_set:L275, finish_from_model_result:L302, safe_check_output:L308
  - 直接参照試験 · `tests/test_output_completeness.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-013

- `ai_structured_output.py` · Policy:L25, Reject:L33, parse_strict:L63, field_state:L115, check_ast:L163, check_obligation:L263, canonical:L343, ingest:L353, convert_json_array:L464, strip_code_fence:L477
  - 直接参照試験 · `tests/test_ai_structured_output.py`, `tests/test_ai_structured_output_store.py`
- `ai_structured_output_store.py` · sha256:L21, schema_digest:L27, CapabilityProfile:L34, normalize_output:L44, plan_restructure:L90, UnknownVersion:L102, ArtifactStore:L106, commit_transaction:L195, handoff:L212, peak_rss_bytes:L235, environment:L264, measure_ingest:L269
  - 直接参照試験 · `tests/test_ai_structured_output_store.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

## #637 · SEC-014〜018

### SEC-014

- `evidence_workbench.py` · projection:L13, evaluate:L90, action:L149
  - 直接参照試験 · `tests/test_evidence_workbench.py`
- `source_evidence_links.py` · normalize:L22, find_occurrences:L27, inspect_link:L154, review_obligations:L258, build_ledger:L314, mark_stale:L447
  - 直接参照試験 · `tests/test_source_evidence_links.py`, `tests/test_source_evidence_locators.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-015

- `negative_workbench.py` · context:L17, evaluate:L53, action:L208
  - 直接参照試験 · `tests/test_negative_workbench.py`
- `negative_decision.py` · decision_issues:L36, decision_diagnostics:L97, evaluate_condition:L110, applicability_issues:L142, search_trace_status:L155, search_outcome:L165, missing_description_status:L172, to_obligation_result:L199, open_state_result:L217, is_stale:L228, review_packet:L234, review_obligation:L240, compare_review:L245, transition:L254, rediscover_requirement:L264, coverage:L275
  - 直接参照試験 · `tests/test_negative_decision.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-016

- `pass_workbench.py` · validate_passes:L22, make_policy:L41, recover_set_digest:L67, plan_path:L78, activate:L93, pass_info:L130, blind_package:L134, action:L171, require_prepared:L298, main:L309
  - 直接参照試験 · `tests/test_compare_workbench.py`, `tests/test_pass_workbench.py`, `tests/test_source_coverage_browser.py`
- `analysis_pass.py` · IsolationError:L21, build_package:L29, check_access:L52, independence_record:L64, Pass:L79, expected_obligations:L109, obligation_pass_count:L114, plan_passes:L122, prepare_pass:L147, record_attempt:L159, reclassify_if_contaminated:L164, resume:L172, mark_stale:L179, negative_review_stage:L183, ResultSet:L192, additional_pass_decision:L241, independent_pass_count:L250
  - 直接参照試験 · `tests/test_analysis_pass.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-017

- `interpretation_compare.py` · validate_record:L13, compare_lanes:L71
  - 直接参照試験 · `tests/test_interpretation_compare.py`
- `extraction_compare.py` · Unsupported:L24, check_guards:L96, common_guard_conflict:L125, compare_pair:L141, compare_one_to_many:L181, build_scope:L206, find_candidates:L221, comparison_state:L253, metrics:L257
  - 直接参照試験 · `tests/test_extraction_compare.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-018

- `review_workbench.py` · load_plan:L22, create_recheck:L32, create_plan:L51, prepare_input:L75, action:L99, record_result:L223, transition:L252
  - 直接参照試験 · `tests/test_review_workbench.py`
- `gap_workbench.py` · review_counts:L42, available_actions:L81, archived_gaps:L103, GapEvaluation:L128, evaluate_basis:L169, DownstreamIndex:L173, downstream:L201, view:L275, submit:L324
  - 直接参照試験 · `tests/test_gap_downstream.py`, `tests/test_gap_workbench.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

## #638 · SEC-019〜020

### SEC-019

- `reference_workbench.py` · scope_binding:L13, candidate_sections:L18, implicit_candidates:L35, apply_publication:L43, inventory:L83, action:L159
  - 直接参照試験 · `tests/test_coverage_dashboard_projection.py`, `tests/test_coverage_resolution.py`, `tests/test_human_review_store.py`, `tests/test_reference_workbench.py`
- `reference_resolution.py` · extract_references:L40, build_index:L64, resolve:L75, make_edge:L112, validate_edge:L128, update_edge:L145, trace_reviewed:L157, trace:L228, coverage:L263, mark_stale:L287
  - 直接参照試験 · `tests/test_reference_resolution.py`, `tests/test_reference_workbench.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-020

- `semantic_graph_workbench.py` · load_version:L14, review_delta:L43, edge_at:L116, exploration:L124, from_drafts:L215, atom_candidates:L265, rebase:L283, action:L339
  - 直接参照試験 · `tests/test_semantic_graph_workbench.py`, `tests/test_source_coverage_browser.py`
- `semantic_graph.py` · node_key:L44, build:L61, index:L118, obligations:L131, run_patterns:L197, rates:L361, mark_stale:L371
  - 直接参照試験 · `tests/test_semantic_graph.py`, `tests/test_source_coverage_browser.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

## #639 · SEC-021〜024

### SEC-021

- `combination_workbench.py` · wire_numbers:L22, domain_integer:L33, normalize_guard_integers:L43, ensure_output_index:L57, bound_evidence:L100, prepare:L117, resource_set:L225, graph_groups:L242, current_graph_digest:L278, action:L290
  - 直接参照試験 · `tests/test_combination_workbench.py`
- `condition_combination.py` · digest:L15, int_range:L19, numeric_boundary_values:L23, occupancy_candidates:L32, domain_values:L36, total_count:L49, row_at:L56, exhaustive_chunk:L68, pairwise:L78, covering_array:L112, symbolic_regions:L152, evaluate:L224, classify_output:L254, row_state:L294, evaluate_rows:L306, constraints_eliminate_all:L324, coverage:L329, domain_digest:L348, mark_stale:L352, expected_set_digest:L358, resume_check:L362
  - 直接参照試験 · `tests/test_condition_combination.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-022

- `sequence_workbench.py` · validate_time_condition:L16, prepare:L25, indexes:L102, evaluate:L112, action:L199
  - 直接参照試験 · `tests/test_sequence_workbench.py`
- `sequence_plan.py` · event_ids:L11, event:L17, boundary_offsets:L27, Plan:L31
  - 直接参照試験 · `tests/test_sequence_workbench.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-023

- `formal_workbench.py` · prepare:L15, execute:L77, interpretation:L119, execute_static_batch:L129, action:L174
  - 直接参照試験 · `tests/test_formal_assumption_audit.py`, `tests/test_formal_solver.py`, `tests/test_formal_workbench.py`, `tests/test_formal_workbench_gateway.py`
- `formal_solver.py` · Unsupported:L8, digest:L12, type_key:L16, Compiler:L38, solve:L297
  - 直接参照試験 · `tests/test_formal_solver.py`, `tests/test_formal_workbench.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-024

- `finding_workbench.py` · graph_run_summary:L18, search_manifest:L52, upstream:L76, restore:L142, source_changed:L148, action:L161
  - 直接参照試験 · `tests/test_finding_workbench.py`, `tests/test_semantic_graph_workbench.py`
- `implicit_gap.py` · classify:L21, register:L56
  - 直接参照試験 · `tests/test_implicit_gap.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

## #640 · SEC-025〜028

### SEC-025

- `coverage_workbench.py` · open_db:L18, refresh_entries:L92, action:L174
  - 直接参照試験 · `tests/test_completion_workbench.py`, `tests/test_coverage_dashboard_projection.py`, `tests/test_coverage_resolution.py`, `tests/test_coverage_workbench.py`, `tests/test_human_review_store.py`, `tests/test_retry_workbench.py`
- `coverage_sources.py` · member:L26, open_store:L39, graph_version:L47, describe:L59, specialized:L137, shard_source:L353
  - 直接参照試験 · `tests/test_coverage_workbench.py`

残確認 · 階層 union と大規模差分集計の実データ照合は未確認。

### SEC-026

- `completion_workbench.py` · gid:L37, number:L41, db_open:L45, file_digest:L65, policy_body:L73, metric_gate:L120, exploration_bound:L178, formal_quality:L218, fingerprints:L250, output_checks:L268, evaluate_current:L333, human:L441, load_policy:L445, load_evaluation:L454, action:L461
  - 直接参照試験 · `tests/test_completion_workbench.py`
- `completion_gate.py` · stage_gates:L38, set_digest:L71, snapshot_digest:L76, gate_deps:L81, topological_order:L89, validate_policy:L110, evaluate_gate:L167, evaluate:L272, overall_status:L309, build_manifest:L326, save_manifest:L340
  - 直接参照試験 · `tests/test_completion_gate.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-027

- `retry_workbench.py` · open_db:L45, ledger_open:L63, event:L71, get_job:L75, get_policy:L85, policy_body:L92, human:L109, current_evaluation:L113, plan_batch:L127, obligation_id:L237, ensure_ledger:L241, attempts:L259, budget_usage:L263, refresh_state:L281, handoff_sources:L287, retry_manifest:L311, action:L323
  - 直接参照試験 · `tests/test_retry_workbench.py`
- `requeue_scheduler.py` · digest:L36, remaining_sets:L40, validate_policy:L48, plan_requeue:L54, check_partition:L103, handoff_package:L116, RequeueLedger:L127
  - 直接参照試験 · `tests/test_requeue_scheduler.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-028

- `change_workbench.py` · db_open:L33, readonly:L60, identity_rows:L70, stamp:L98, classify:L103, correspond:L118, old_scope:L170, graph_version:L185, graph_file:L198, event:L202, load_plan:L206, fresh:L213, add_graph:L221, build:L246, step:L290, summary:L311, finalize:L322, human:L389, action:L393, completion_blockers:L558
  - 直接参照試験 · `tests/test_change_workbench.py`
- `change_impact.py` · ImpactRows:L9, explain_page:L24, review_action:L36, compare:L58, eco_report:L225, retest_preview:L245, page:L300
  - 直接参照試験 · `tests/test_change_impact.py`, `tests/test_change_impact_spec_delta.py`, `tests/test_deterministic_impact.py`, `tests/test_eco_report.py`, `tests/test_impact_retest_preview.py`, `tests/test_requirement_identity_revision.py`, `tests/test_three_kind_change_impact.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

## #641 · SEC-029〜031

### SEC-029

- `evaluation_workbench.py` · mid:L33, ratio:L37, index:L45, dataset_body:L56, score:L86, db_open:L183, human:L198, load:L202, put:L209, check_partition:L216, run_body:L224, candidates:L274, comparison:L290, structural:L348, action:L371
  - 直接参照試験 · `tests/test_evaluation_workbench.py`
- `ai_quality_eval.py` · role_recall:L9, precision:L14, duplicates:L19, span_iou:L23, hallucinated_ids:L30, false_alarm_rate:L34, leaked_gold:L38, remaining:L42, run_status:L46, compare_runs:L52, evaluate:L59
  - 直接参照試験 · `tests/test_ai_quality_eval.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-030

- `golden_workbench.py` · db_open:L16, human:L31, event:L35, get:L39, validate:L48, generate:L77, annotation_diff:L113, authorize:L127, check_splits:L141, action:L151
  - 直接参照試験 · `tests/test_golden_workbench.py`
- `golden_dataset.py` · digest:L24, validate_manifest:L28, public_package:L48, check_public_package:L53, can_view_holdout:L59, fifo_write_oracle:L63
  - 直接参照試験 · `tests/test_golden_dataset.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

### SEC-031

- `mutation_workbench.py` · db_open:L14, event:L32, source:L36, load_plan:L58, reconstruct:L65, action:L79
  - 直接参照試験 · `tests/test_mutation_workbench.py`
- `structured_mutation.py` · registry:L39, replacement:L44, mutate:L78, chain:L122
  - 直接参照試験 · `tests/test_mutation_workbench.py`

残確認 · 元 Issue の受入条件と実行証跡を要求単位で照合する。

## #642 · SEC-032〜036

### SEC-032

- `coverage_dashboard.py` · readonly:L11, overview:L21, selected:L45, matrix:L58, page:L84, gates:L113
  - 直接参照試験 · `tests/test_coverage_dashboard_projection.py`
- `coverage_report.py` · measurements:L13, report:L28, map_split_to_obligations:L189, map_interface_candidates_to_obligations:L206, map_memory_cells_to_obligations:L217, map_interrupt_candidates_to_obligations:L233, map_power_candidates_to_obligations:L246, map_ordering_candidates_to_obligations:L253, known_obligation_ids:L260, map_arbitration_candidates_to_obligations:L268, map_dft_candidates_to_obligations:L277, map_soc_candidates_to_obligations:L286, summary:L300, map_numeric_candidates:L305, map_fsm_candidates:L330, map_configuration_candidates:L335, map_ras_candidates:L342, map_address_space_candidates:L355, map_chiplet_candidates:L360, map_coherency_candidates:L365, map_csr_candidates:L370, map_performance_candidates:L375, map_clock_reset_candidates:L380, functional_coverage_digest:L388, check_functional_coverage:L393, measurement_state:L425, check_code_coverage:L446, dashboard:L497
  - 直接参照試験 · `tests/test_address_space_exploration.py`, `tests/test_arbitration_contract_exploration.py`, `tests/test_chiplet_contract_exploration.py`, `tests/test_clock_reset_domain_exploration.py`, `tests/test_coherency_contract_exploration.py`, `tests/test_configuration_contract_exploration.py`, `tests/test_coverage_dashboard.py`, `tests/test_coverage_report.py`, `tests/test_datapath_numeric_exploration.py`, `tests/test_dft_contract_exploration.py`, `tests/test_evidence.py`, `tests/test_expression_engine_exploration.py`, `tests/test_fsm_contract_exploration.py`, `tests/test_functional_coverage_http.py`, `tests/test_functional_coverage_model.py`, `tests/test_independent_link_impl_result_coverage.py`, `tests/test_interface_contract_exploration.py`, `tests/test_interrupt_contract_exploration.py`, `tests/test_memory_contract_exploration.py`, `tests/test_performance_contract_exploration.py`, `tests/test_power_contract_exploration.py`, `tests/test_ras_contract_integration.py`, `tests/test_register_map_exploration.py`, `tests/test_soc_consistency_exploration.py`, `tests/test_solver_reachability_exploration.py`, `tests/test_transaction_ordering_exploration.py`

残確認 · 階層比較、保存ビュー、全証跡遷移と AI 品質タブが未実装。

### SEC-033

- `source_map_projection.py` · index:L17, source_element:L60, original_pdf:L71, original_window:L86, locate:L110, page:L120
  - 直接参照試験 · `tests/test_source_map_projection.py`
- `source_coverage_map.py` · page_matrix:L22, to_viewport:L39, from_viewport:L44, bbox_to_viewport:L51, classify:L56, worst:L94, aggregate:L101, check_snapshot:L116, summarize_obligations:L124
  - 直接参照試験 · `tests/test_source_coverage_map.py`

残確認 · PDF/DOCX 原本 overlay と全レイヤーの実データ接続が未実装。

### SEC-034

- `human_review_store.py` · policy:L15, store:L25, obligation:L39, replay:L58, dependencies:L73, queue_order:L97, read_page:L120, decide:L150, bulk_approve:L208, gate_input:L275
  - 直接参照試験 · `tests/test_human_review_store.py`
- `human_review.py` · ReviewError:L20, VersionConflict:L24, Obligation:L29, make_obligation:L60, expected_set:L69, queue:L80, apply_decision:L93, mark_revision:L152, close_with_commit_only:L160, group_candidates:L168, bulk_ineligible:L177, BulkPreview:L192, bulk_preview:L199, bulk_commit:L215, summarize:L231
  - 直接参照試験 · `tests/test_human_review.py`

残確認 · 本人認証、バルク操作、Gate 連携が未実装。

### SEC-035

- `ai_session_exchange.py` · profiles:L11, path_for:L22, export:L28, read_result:L44
  - 直接参照試験 · `tests/test_ai_session_exchange.py`
- `run_workbench.py` · key:L12, load:L17, open_shard:L35, page:L80, action:L118, locator_ref:L343, structured_manifest:L347, structured_output:L374, output_manifest:L447, inspect_output:L463, resolve_output:L510, package:L541
  - 直接参照試験 · `tests/test_compare_workbench.py`, `tests/test_run_workbench.py`, `tests/test_source_coverage_browser.py`

残確認 · CLI 自動実行、OS 隔離と利用制限の実機確認が未実施。

### SEC-036

- `sec036_benchmark.py` · expected_status:L18, run:L22
  - 直接参照試験 · `tests/test_sec036_benchmark.py`
- `performance_scale.py` · build_measurement:L21, group_by_condition:L48, save_measurement_report:L59, limit_basis:L85, check_transfer:L90, product_size:L108, combination_page:L117, resource_decision:L135, apply_limit:L147, index_digest:L155, incremental_index_check:L160, check_measurement_set:L167, stress_count:L176
  - 直接参照試験 · `tests/test_performance_scale.py`, `tests/test_performance_scale_wiring.py`

残確認 · 合成索引ベンチ以外の実原本・UI・RSS・p95 は未測定。
