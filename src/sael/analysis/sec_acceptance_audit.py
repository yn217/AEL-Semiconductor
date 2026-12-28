"""Focused, requirement-level SEC-AUDIT-01–05 evidence inspection."""
import argparse
import ast
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import unittest

from sael.project.resources import RESOURCE_ROOT

ROOT = RESOURCE_ROOT

# Each entry names a specific observable check and its focused test. These
# mappings are review aids; they do not establish independent acceptance.
CHECKS = {
    'SEC-001': [
        ('原本変更と版固定', 'test_spec_inventory_preservation:InventoryPreservationTests.test_changed_original_is_stale_and_pinned_revision_survives'),
        ('破損アーカイブ拒否', 'test_spec_inventory_preservation:InventoryPreservationTests.test_corrupted_archive_cannot_be_reused'),
        ('抽出中の変更検出', 'test_document_source:DocumentTests.test_extract_streams_original_and_rejects_changes')],
    'SEC-002': [
        ('表と脚注の位置保持', 'test_document_structure:MarkdownTests.test_table_rows_keep_headers_footnote_and_empty_cells'),
        ('未知領域保持', 'test_document_structure:MarkdownTests.test_unparsed_html_is_kept_and_summary_never_claims_semantic_completion'),
        ('空の PDF テキスト層', 'test_document_source:DocumentTests.test_pdf_page_without_text_is_marked_without_claiming_ocr')],
    'SEC-003': [
        ('移動時の識別', 'test_source_identity:MatchTest.test_page_shift_and_moved_keeps_sources'),
        ('曖昧な重複', 'test_source_identity:MatchTest.test_indistinguishable_duplicates_are_ambiguous'),
        ('分割と統合の候補', 'test_source_identity:MatchTest.test_split_and_merge_detected_as_proposals'),
        ('原本再確認', 'test_source_identity_integrity:SourceIdentityIntegrityTests.test_reused_revision_cannot_change_hash_or_skip_source_recheck')],
    'SEC-004': [
        ('未知の分母', 'test_source_coverage_ledger:AggregateTests.test_unknown_or_missing_elements_never_fix_denominator'),
        ('未処理ページ', 'test_source_coverage_ledger:AggregateTests.test_one_unprocessed_page_in_500_is_not_complete'),
        ('根拠の所有権', 'test_source_coverage_integrity:SourceCoverageIntegrityTest.test_source_ownership_and_containment_are_validated')],
    'SEC-005': [
        ('観点の版管理', 'test_extraction_perspectives:LibraryTests.test_versioning_history_and_digest'),
        ('義務分母', 'test_extraction_perspectives:ObligationTests.test_8420_by_30_is_252600_and_paging_is_lazy'),
        ('未処理観点', 'test_perspective_contract_integrity:PerspectiveContractIntegrityTests.test_invalid_latest_attempt_never_counts_an_older_success')],
    'SEC-006': [
        ('10 pack と 8 観点', 'test_ip_perspective_packs:PackRegistry.test_ten_packs_eight_perspectives_unique'),
        ('適用不明の保持', 'test_ip_perspective_packs:Applicability.test_unknown_profile_stays_undetermined_not_excluded'),
        ('複合 IP', 'test_ip_perspective_packs:Applicability.test_dma_axi_cdc_keeps_common_and_all_packs')],
    'SEC-007': [
        ('未解決値保持', 'test_requirement_atoms:DraftTest.test_null_must_be_declared_and_zero_is_a_value'),
        ('意味反転の検出', 'test_requirement_atoms:EquivalenceTest.test_or_to_and_is_not_equivalent_with_counterexample'),
        ('矛盾する前提', 'test_requirement_atoms:EquivalenceTest.test_contradictory_assumptions_are_vacuous_not_proved')],
    'SEC-008': [
        ('明示根拠', 'test_requirement_origin:OriginTest.test_explicit_requires_quote_revision_location'),
        ('逆命題を明示としない', 'test_requirement_origin:OriginTest.test_converse_is_not_explicit'),
        ('仮定の利用制限', 'test_requirement_origin:OriginTest.test_assumption_not_formal_pass')],
    'SEC-009': [
        ('主原文と補助文脈', 'test_ai_task_planner:PlannerTest.test_assignment_matches_expected_and_supplementary_not_counted'),
        ('不足コンテキスト', 'test_ai_task_planner:PlannerTest.test_missing_required_context_blocks_not_drops'),
        ('未割当と重複', 'test_ai_task_planner:PlannerTest.test_detects_unassigned_duplicate_unknown_version_scope')],
    'SEC-010': [
        ('推論予算', 'test_token_budget:Budget.test_reasoning_not_double_counted'),
        ('未計測値', 'test_token_budget:Budget.test_unknown_never_zero'),
        ('品質上限', 'test_token_budget:Budget.test_capacity_residual_and_quality_cap'),
        ('承認と復元', 'test_planner_budget:PlannerBudgetTest.test_policy_approval_and_rollback')],
    'SEC-011': [
        ('staging と確定の分離', 'test_run_ledger:StateTests.test_staging_alone_is_not_done'),
        ('期限切れ fencing', 'test_run_ledger_recovery_receipts:RecoveryReceiptTests.test_expired_worker_cannot_commit_before_sweep'),
        ('破損した復旧証跡', 'test_run_ledger_recovery_receipts:RecoveryReceiptTests.test_recovery_excludes_corrupt_result_and_blocks_dispatch')],
    'SEC-012': [
        ('重複と欠落', 'test_output_completeness:OutputCompletenessTest.test_count_match_but_duplicates_and_missing'),
        ('破損と打切り', 'test_output_completeness:OutputCompletenessTest.test_truncation_and_broken_record'),
        ('否定の根拠', 'test_output_completeness:OutputCompletenessTest.test_negative_without_reason_and_empty')],
    'SEC-013': [
        ('重複キー拒否', 'test_ai_structured_output:StrictParseTests.test_duplicate_key'),
        ('型と列挙値', 'test_ai_structured_output:SchemaTests.test_missing_field_type_enum_unknown'),
        ('世代再検査', 'test_ai_structured_output_store:VersionTests.test_lease_generation_rechecked_at_commit')],
    'SEC-014': [
        ('原文所有権', 'test_source_evidence_integrity:SourceEvidenceIntegrityTests.test_occurrence_and_view_must_be_proven'),
        ('部分根拠', 'test_source_evidence_integrity:SourceEvidenceIntegrityTests.test_nested_sections_use_interval_union_and_partial_clauses_remain'),
        ('意味支持の分離', 'test_source_evidence_integrity:SourceEvidenceIntegrityTests.test_human_support_and_inference_premises_are_separate')],
    'SEC-015': [
        ('否定根拠', 'test_negative_decision:DecisionIssueTest.test_rejects_missing_reason_evidence_scope'),
        ('未解決参照', 'test_negative_decision:DecisionIssueTest.test_ip_wide_needs_resolved_references'),
        ('独立確認', 'test_negative_workbench:NegativeWorkbenchTest.test_independent_review_and_human_approval')],
    'SEC-016': [
        ('同一義務集合', 'test_analysis_pass:T.test_ab_same_expected_set_and_unrun_visible'),
        ('結果隔離', 'test_analysis_pass:T.test_package_rejects_prior_results'),
        ('セッション再利用拒否', 'test_pass_workbench:PassWorkbenchTest.test_preparation_rejects_reused_session')],
    'SEC-017': [
        ('条件束縛の差分', 'test_interpretation_compare:CompareTest.test_swapped_condition_bindings_are_not_agreement'),
        ('未処理の保持', 'test_interpretation_compare:CompareTest.test_agreement_is_candidate_only_and_unprocessed_kept'),
        ('反例と未定義', 'test_extraction_compare:ExtractionCompareTest.test_unspecified_is_not_zero')],
    'SEC-018': [
        ('独立再検査', 'test_review_workbench:ReviewWorkbenchTest.test_fresh_recheck_after_blind_finding'),
        ('原文拘束', 'test_review_workbench:ReviewWorkbenchTest.test_real_source_is_bound_to_review_input'),
        ('解決時点の再検査', 'test_gap_workbench:GapWorkbenchTest.test_resolve_from_superseded_snapshot_or_recheck_is_refused')],
    'SEC-019': [
        ('参照循環', 'test_reference_resolution:ReferenceResolutionTest.test_cycle_terminates_without_contradiction_claim'),
        ('探索上限の frontier', 'test_reference_resolution:ReferenceResolutionTest.test_depth_limit_keeps_frontier'),
        ('重複ラベル', 'test_reference_resolution:ReferenceResolutionTest.test_duplicate_label_is_ambiguous'),
        ('外部原文', 'test_reference_workbench:ReferenceWorkbenchTest.test_external_standard_requires_provided_source')],
    'SEC-020': [
        ('同名信号の分離', 'test_semantic_graph:BuildTest.test_same_name_different_path_stays_separate'),
        ('優先順位と領域', 'test_semantic_graph:PatternTest.test_priority_and_domain_candidates_are_scoped'),
        ('共有更新候補', 'test_semantic_graph:PatternTest.test_fifo_multiple_updaters'),
        ('原文拘束', 'test_semantic_graph_workbench:SemanticGraphWorkbenchTest.test_source_bound_review_and_exploration')],
}

OPEN = {
    'SEC-001': '暗号 PDF、実プロセス強制終了と再開、全形式の上限実測',
    'SEC-002': '実 PDF/DOCX の図表・座標・結合セル・脚注の全面照合',
    'SEC-003': '実文書の版移動と承認継承の独立レビュー',
    'SEC-004': '未解析領域を含む大規模実測と既存検証 coverage の全経路互換',
    'SEC-005': '実仕様全体の観点妥当性と人間による分母確認',
    'SEC-006': '各 IP 実仕様の適用条件と除外根拠の独立確認',
    'SEC-007': '自然言語の分解結果と原文の意味一致の独立確認',
    'SEC-008': '実要求の出典・派生根拠の独立確認',
    'SEC-009': '実規模原文の全義務と割当結果の照合',
    'SEC-010': '実モデルの利用量と品質比較、承認済み上限の確認',
    'SEC-011': '実プロセス障害と複数 OS での復旧受入',
    'SEC-012': '実モデル応答の意味的省略と構造受理の独立確認',
    'SEC-013': '実モデル出力と全登録経路の契約適合',
    'SEC-014': '実仕様の図表を含む意味支持と人間の根拠審査',
    'SEC-015': '実仕様の横断探索と独立した否定判断',
    'SEC-016': '独立実行環境での隔離とモデル間の独立性',
    'SEC-017': '実要求の意味等価性の独立審査',
    'SEC-018': '実仕様の独立レビューと後続再検査',
    'SEC-019': '実文書間の全参照と取得・承認の独立確認',
    'SEC-020': '100000 node / 500000 edge 負荷と正式な型・探索契約の全面照合',
}


def selector_info(selector):
    if not isinstance(selector, str) or not re.fullmatch(
            r'test_[A-Za-z0-9_]+:[A-Za-z_][A-Za-z_0-9]*\.test_[A-Za-z_0-9]+', selector):
        return False
    module, name = selector.split(':', 1)
    cls, method = name.split('.', 1)
    path = ROOT / 'tests' / 'unit' / (module + '.py')
    if not path.is_file():
        return False
    tree = ast.parse(path.read_text(encoding='utf8'))
    return any(isinstance(c, ast.ClassDef) and c.name == cls and
               any(isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and m.name == method
                   for m in c.body) for c in tree.body)


def fingerprint():
    paths = [p for folder in ('src/sael', 'tests/unit', 'tests/contracts', 'contracts', 'specifications', 'docs', 'audit')
             for p in (ROOT / folder).rglob('*') if p.is_file()
             and p.suffix in ('.py', '.json', '.md', '.yaml', '.yml')
             and '__pycache__' not in p.parts]
    h = hashlib.sha256()
    for p in sorted(paths):
        h.update(p.relative_to(ROOT).as_posix().encode() + b'\0')
        h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def worker(selectors):
    sys.path.insert(0, str(ROOT / 'tests' / 'unit'))
    results = {}
    for selector in selectors:
        module, name = selector.split(':', 1)
        suite = unittest.defaultTestLoader.loadTestsFromName(module + '.' + name)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            result = unittest.TestResult()
            suite.run(result)
        state = ('passed' if result.testsRun == 1 and result.wasSuccessful() and not result.skipped
                 and not result.expectedFailures else 'failed_or_incomplete')
        results[selector] = dict(state=state, run=result.testsRun, failures=len(result.failures),
            errors=len(result.errors), skipped=len(result.skipped), expectedFailures=len(result.expectedFailures),
            unexpectedSuccesses=len(result.unexpectedSuccesses))
    return results


def run_audit(checks_by_requirement, outstanding, requirement=None, execute=False):
    """Run explicitly mapped checks for one requirement, preserving open review items."""
    selected = [requirement] if requirement else sorted(checks_by_requirement)
    if any(k not in checks_by_requirement or k not in outstanding for k in selected) or execute and not requirement:
        raise ValueError('execution requires one SEC requirement')
    before = fingerprint()
    selectors = list(dict.fromkeys(s for k in selected for _, s in checks_by_requirement[k]))
    valid = {s: selector_info(s) for s in selectors}
    evidence, command, error = {}, None, None
    if execute and all(valid.values()):
        command = ['python', '-m', 'sael.analysis.sec_acceptance_audit', '--worker', *selectors]
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        try:
            p = subprocess.run([sys.executable, *command[1:]], cwd=ROOT, env=env,
                               capture_output=True, text=True, timeout=120, check=False)
            if p.returncode:
                error = 'worker failed'
            else:
                evidence = json.loads(p.stdout)
        except (subprocess.TimeoutExpired, ValueError, OSError):
            error = 'worker unavailable or timed out'
    after = fingerprint() if execute else before
    rows = {}
    for k in selected:
        checks = []
        for title, s in checks_by_requirement[k]:
            result = evidence.get(s)
            state = ('missing_reference' if not valid[s] else 'stale' if after != before else
                     (result or {}).get('state', 'execution_unavailable' if execute else 'not_run'))
            if state == 'passed' and (result.get('run') != 1 or any(result.get(n) != 0 for n in
                    ('failures', 'errors', 'skipped', 'expectedFailures', 'unexpectedSuccesses'))):
                state = 'invalid_evidence'
            checks.append(dict(requirement=title, selector=s, evidenceState=state, result=result))
        rows[k] = dict(checks=checks, acceptance='unverified', outstanding=outstanding[k])
    return dict(sourceFingerprint=before, finalSourceFingerprint=after, sourceUnchanged=before == after,
                environment=dict(python=platform.python_version(), platform=platform.platform()),
                command=command, executionError=error, requirements=rows)


def audit(requirement=None, execute=False):
    return run_audit(CHECKS, OPEN, requirement, execute)


def recorded_state(report, current):
    """A historical execution is current only for its unchanged source tree."""
    if not isinstance(report, dict) or report.get('sourceUnchanged') is not True:
        return 'invalid'
    if report.get('sourceFingerprint') != current or report.get('finalSourceFingerprint') != current:
        return 'stale'
    rows = report.get('requirements', {})
    checks = [c for row in rows.values() for c in row.get('checks', [])]
    if not checks or not report.get('command') or report.get('executionError'):
        return 'invalid'
    for c in checks:
        r = c.get('result') or {}
        if (c.get('evidenceState') != 'passed' or r.get('state') != 'passed' or r.get('run') != 1
                or any(r.get(k) != 0 for k in ('failures', 'errors', 'skipped', 'expectedFailures', 'unexpectedSuccesses'))):
            return 'invalid'
    return 'current_focused'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--requirement', choices=sorted(CHECKS))
    parser.add_argument('--run', action='store_true', help='execute only the selected requirement checks')
    parser.add_argument('--recorded', action='store_true', help='inspect the saved focused evidence without execution')
    parser.add_argument('--worker', nargs='+', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        if not all(selector_info(s) for s in args.worker):
            parser.error('unknown selector')
        print(json.dumps(worker(args.worker)))
        return 0
    if args.run and not args.requirement:
        parser.error('--run requires --requirement')
    if args.recorded:
        if args.run:
            parser.error('--recorded and --run are mutually exclusive')
        path = ROOT / 'evidence/core/sec-audit-01-05-focused.json'
        saved = json.loads(path.read_text(encoding='utf8'))
        current = fingerprint()
        print(json.dumps([dict(requirement=next(iter(r['requirements'])), state=recorded_state(r, current),
                               sourceFingerprint=r.get('sourceFingerprint')) for r in saved['focused']
                          if not args.requirement or args.requirement in r['requirements']], indent=2))
        return 0
    report = audit(args.requirement, args.run)
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return int(args.run and (not report['sourceUnchanged'] or report['executionError'] is not None or
        any(c['evidenceState'] != 'passed' for r in report['requirements'].values() for c in r['checks'])))


if __name__ == '__main__':
    raise SystemExit(main())
