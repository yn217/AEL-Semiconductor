# MVP 必須要件の確認表

対象は [製品要求](../product/01-product-requirements.md) の MUST と [受入基準](05-acceptance.md) の M0〜M2。実装箇所と確認用の試験を示す。試験名の記載は合格や独立承認を意味しない。

| 要件 | 実装の確認箇所 | 確認方法 |
|---|---|---|
| PRD-001 | `source_index.py`、`viewer/markdown-line.js` | `test_source_range.py`、`viewer_markdown.py` |
| PRD-002 | `schemas/record.schema.json`、`model_loader.py` | `test_model_cli.py`、`viewer_manual_requirement.py` |
| PRD-003 | `browse.py`、`resolver.py` | `test_resolver.py`、`viewer_impact.py` |
| PRD-004 | `viewer/app.js`、`viewer/link-overlay.js` | `viewer_smoke.py`、`viewer_link_overlay.py` |
| PRD-005 | `browse.py`、`viewer/artifact-tabs.js` | `test_compact_impact.py`、`viewer_artifact_tabs.py` |
| PRD-006 | `viewer/review.js`、`viewer/app.js` | `viewer_link_overlay.py` |
| PRD-007 | `sv_adapter.py`、`resolver.py` | `test_sv_adapter.py`、`test_resolver.py` |
| PRD-008 | `model_loader.py`、`reviews.py` | `test_reviews.py`、`viewer_review.py` |
| PRD-009 | `coverage_report.py`、`evidence.py`、`viewer/matrix.js` | `test_evidence.py`、`viewer_functional_coverage.py` |
| PRD-010 | `evidence.py`、EvidenceRun スキーマ | `test_evidence.py` |
| PRD-011 | `browse.py`、`source_diff.py`、`model_loader.py` | `test_change_impact.py`、`test_verified_load.py` |
| PRD-012 | `sael.py`、`model_loader.py` | `test_model_cli.py` |
| PRD-013 | `coverage_report.py`、`viewer/matrix.js` | `test_matrix_index.py`、`viewer_matrix_coverage.py` |
| PRD-014 | `reviews.py`、`viewer/source-diff.js` | `test_reviews.py`、`viewer_pattern_diff.py` |
| PRD-015 | `serve.py`、`providers.py` | `test_browse_http.py`、`test_providers.py` |
| PRD-024 | `project_init.py`、`spec_import.py` | `test_init.py`、`test_spec_import.py` |

## 判定に残る事項

* 全受入 ID の試験参照は `python acceptance_audit.py` で確認する。個別実行は `--run AT-XXX` を指定する。
* 受入条件全体の実機操作、実ブラウザのズーム、独立レビューと PR 添付は未承認。自動試験の成功だけでは受入済みにしない。
* `python acceptance_audit.py --recorded` は保存済みの対象単体試験を現行ソースの指紋、
  実行コマンド、件数、失敗・スキップ数と照合する。`current_focused` は対象試験の記録が
  現行版に一致することを示す。受入承認は別途必要。`stale` は再実行を要する。
* 大規模性能の測定条件と制限は [実行時設計](../workbench/34-workbench-runtime.md) を参照する。実 SoC と実 EDA の性能は未検証。
* M3 以降の項目は段階ごとに確認する。未実装範囲を MVP の合格に算入しない。

## M2 リリース判定の対象範囲

`release_gate.py` は PRD の MUST、DEV-001〜020、AT-001〜027/030、UIA-01〜10 と、組合せ受入対応表の M2 項目を最低対象として検査する。手動確認項目も証跡が必要。対象一覧の省略や異なる `policyDigest` は判定を止める。`m2_policy_digest()` が現行の対象一覧のハッシュを返す。

組合せ対応表はレビュー案であり、一覧への採用は受入承認を意味しない。対応関係や適用範囲を変更する場合は仕様レビューを行い、ポリシーと承認を更新する。判定結果は `ready_for_review` までで、人の承認は別途必要。
