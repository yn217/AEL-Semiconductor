"""Focused SEC-AUDIT-06–09 checks. Test evidence does not confer acceptance."""
import argparse
import json
from sael.analysis.sec_acceptance_audit import run_audit, selector_info

CHECKS = {
    'SEC-021': [('未探索条件', 'test_combination_workbench:CombinationWorkbenchTest.test_resource_subsets_preserve_unexplored_and_unknown'),
                ('未定義出力', 'test_combination_workbench:CombinationWorkbenchTest.test_bound_approval_resume_and_undefined_outputs')],
    'SEC-022': [('推定値を期待値にしない', 'test_sequence_workbench:SequenceWorkbenchTest.test_inferred_rule_never_defines_expected_value'),
                ('領域間の順序', 'test_sequence_workbench:SequenceWorkbenchTest.test_state_paths_and_cross_domain_order_remain_unproven')],
    'SEC-023': [('初期フレームの仮定', 'test_formal_workbench:FormalWorkbenchTests.test_bmc_applies_assumptions_to_initial_frame'),
                ('実行範囲の隔離', 'test_formal_workbench:FormalWorkbenchTests.test_review_run_and_scope_isolation')],
    'SEC-024': [('検出器変更の失効', 'test_finding_workbench:FindingWorkbenchTests.test_changed_or_missing_detector_invalidates_non_graph_finding'),
                ('履歴', 'test_finding_workbench:FindingWorkbenchTests.test_review_and_history')],
    'SEC-025': [('差分集計', 'test_coverage_workbench:CoverageWorkbenchTests.test_audited_delta_matches_recompute'),
                ('未知と失効', 'test_coverage_workbench:CoverageWorkbenchTests.test_unknown_and_changed_source')],
    'SEC-026': [('期待集合', 'test_completion_gate:CompletionGateTest.test_missing_obligation_is_computed_from_sets_not_claimed_counts'),
                ('人間最終承認', 'test_completion_gate:CompletionGateTest.test_all_pass_needs_human_final_approval')],
    'SEC-027': [('部分再試行', 'test_requeue_scheduler:SchedulerTests.test_partial_success_requeues_only_missing'),
                ('再試行上限', 'test_requeue_scheduler:SchedulerTests.test_attempt_budget_exhausted_is_not_completion')],
    'SEC-028': [('再利用証跡', 'test_change_workbench:ChangeWorkbenchTests.test_reuse_requires_bound_dependency_and_artifact_proofs'),
                ('保守的影響', 'test_change_workbench:ChangeWorkbenchTests.test_conservative_impact_and_approval')],
    'SEC-029': [('評価分母', 'test_evaluation_workbench:EvaluationWorkbenchTests.test_structural_denominator_and_conflicting_verdict'),
                ('独立照合', 'test_evaluation_workbench:EvaluationWorkbenchTests.test_independent_count_oracle')],
    'SEC-030': [('分割隔離', 'test_golden_dataset:GoldenTest.test_family_must_not_span_splits'),
                ('独立裁定', 'test_golden_workbench:GoldenWorkbenchTests.test_independent_annotation_and_export')],
    'SEC-031': [('変異前提', 'test_mutation_workbench:MutationWorkbenchTests.test_typed_chain_and_preconditions'),
                ('盲検パッケージ', 'test_mutation_workbench:MutationWorkbenchTests.test_review_and_blind_package')],
    'SEC-032': [('未知の分母', 'test_sec032_metric_cards:T.test_zero_and_unknown_denominator'),
                ('失効証跡', 'test_coverage_dashboard_model:MetricSliceTest.test_stale_and_synthetic_never_count')],
    'SEC-033': [('原文 leaf 集計', 'test_coverage_source_boundaries:CoverageSourceBoundaryTest.test_source_metric_uses_leaf_elements_and_detects_changed_evidence'),
                ('観点連携', 'test_coverage_source_boundaries:CoverageSourceBoundaryTest.test_perspective_metric_and_map_share_recorded_results')],
    'SEC-034': [('部分承認失効', 'test_human_review:HumanReviewTest.test_rejection_resets_partial_approval'),
                ('履歴再生', 'test_human_review:HumanReviewTest.test_persisted_replay_does_not_restore_revoked_approvals')],
    'SEC-035': [('再開時二重実行防止', 'test_subscription_execution_journal:JournalTests.test_staged_output_survives_restart_and_cannot_redispatch'),
                ('不確実実行', 'test_subscription_execution_journal:JournalTests.test_uncertain_retry_requires_authority_new_generation_and_same_work')],
    'SEC-036': [('チェックポイント整合', 'test_sec036_benchmark:BenchmarkTest.test_checkpoint_rejects_corrupt_coordinates_and_swapped_status'),
                ('計測失敗', 'test_sec036_benchmark:BenchmarkTest.test_measure_records_failures')],
}
OPEN = {
    'SEC-021': '実仕様の巨大条件空間と未探索範囲の独立照合',
    'SEC-022': '実波形と複数 clock domain の時系列を独立確認',
    'SEC-023': '実ソルバー環境と証明範囲の確認',
    'SEC-024': '実設計の検出器結果と人間による裁定',
    'SEC-025': '実規模の全軸集計と差分の独立照合',
    'SEC-026': '実プロジェクトの分母と最終承認',
    'SEC-027': '実プロセス障害と多重 worker の復旧受入',
    'SEC-028': '実 RTL 変更の影響範囲と再検証の独立確認',
    'SEC-029': '実モデルの独立した定量評価と比較',
    'SEC-030': '実仕様の正解裁定と holdout 管理者の確認',
    'SEC-031': '実仕様の変異の妥当性と検出性能の評価',
    'SEC-032': '実プロジェクトの多軸カバレッジの独立照合',
    'SEC-033': '実 PDF/DOCX の位置と未解析範囲の確認',
    'SEC-034': '実利用者の権限と大量レビューの受入',
    'SEC-035': '外部サービスの認証と障害時再開の独立確認',
    'SEC-036': '参照環境の大規模性能、GUI 応答、メモリ実測',
}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--requirement', choices=sorted(CHECKS))
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    if args.run and not args.requirement:
        parser.error('--run requires --requirement')
    report = run_audit(CHECKS, OPEN, args.requirement, args.run)
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return int(args.run and (not report['sourceUnchanged'] or report['executionError'] is not None
               or any(c['evidenceState'] != 'passed' for r in report['requirements'].values() for c in r['checks'])))

if __name__ == '__main__':
    raise SystemExit(main())
