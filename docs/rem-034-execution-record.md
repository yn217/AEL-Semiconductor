# REM-034 実行記録（SAT/SMT・有界到達性・仮定）

対象イシュー: #80（親 #32 / 全体 #13）。段階: M3。候補実装であり、正式採用・独立受入を示さない。

## 対象版
- 基点コミット: acfe523d（gap2/a）。本記録を含むコミットが変更を追加する。
- 有限領域エンジン: `bounded_solver.SOLVER_VERSION = enum-1`。
- 到達性・run_task 契約: `src/sael/analysis/solver_reachability.py`。
- ゲート: `src/sael/analysis/solver_target.py`（`classify_task`）。
- 正式アダプター候補（z3-solver 4.13.4、`requirements.txt` で固定）: `src/sael/analysis/formal_solver.py`。
- 候補アダプター（execute）: `src/sael/analysis/solver_task_adapter.py`。結果は `lane=solver`、`executionEvidence=False`。
- 製品からの呼び出し: CLI `solver-task`（`src/sael/cli/main.py`）のみ。API/GUI には未接続。

## 入出力
- 入力: SolverTask（id, kind, snapshotId, profileId, modelDigest, adapterVersion, assumptions, timeoutMs, resourceLimit, types, domain, terms または transitionModel/bound/target）。
- 出力: SolverResult（status, scope, assumptionStatus, solverVersion, inputDigest, diagnostics, witness, witnessReplay, lane, executionEvidence）。

## 再現コマンドと結果
本コミットで実行したもの:
- `python -c "import z3; print(z3.get_version_string())"`: 4.13.4
- `python -m unittest discover -s tests -p test_solver_task_adapter.py`: 5 件 OK（差分試験を含む。約 48 秒）
- `python -m unittest discover -s tests -p test_formal_solver.py`: 6 件 OK

前回の記録時点で実行したもの（本コミットでは再実行していない。対象ファイルを変更していない）:
- `test_solver_reachability_acceptance.py`: 31 件 OK
- `test_solver_reachability.py`: 83 件 OK
- `test_solver_reachability_model.py`: 17 件 OK
- `test_solver_result_cases.py`: 1 件 OK
- `test_solver_reachability_exploration.py`: 12 件 OK
- `test_bounded_solver.py`: 23 件 OK

## 確認できたこと
- z3 候補アダプターは、8bit 全値の全探索と突き合わせる差分試験（overlap / equivalence / inclusion / 3 条件の gap）で一致する。
- 有限探索の overlap は witness 検証がペアごとの判定（`validate_witness`、solver_reachability.py）になっており、監査で挙げられた 3 条件 overlap（`x < 4`, `x < 2`, `x > 5`）の `WITNESS_MODEL_MISMATCH` は現コードでは再現しない。既存試験で確認済み。
- 非対応演算（`x + 1 == 2`）は `run_task` でソルバー前にゲートされ `unsupported` を返す。
- `run_task` の結果は再現情報（reproduction）を持ち、`save_run` で保存でき、`replay` で再現する。改ざんされた結果は保存を拒否する。

## 未達・制限
- 正式 SAT/SMT アダプターの製品経路（API/GUI）への接続は未実施。CLI の `solver-task` のみ。
- Z3 と他の候補（cvc5 等）の比較と、実測に基づく選定は未実施。docs/91 §8.1 は実測後の選定としている。
- 性能・受入の実測（実 fixture での実行記録、タイムアウト・UNKNOWN の実発生）は未実施。
- `invariant_bounded` の判定規則は docs/91 に定義がないため未実装（finite 経路は `unsupported`）。
- `expectation_conflict` は docs/91 §8.2 の SolverTask kind 一覧にないため `run_task` に追加していない（仕様判断が必要）。
- モデルに snapshotId/profileId が無い場合の照合規則は仕様で未定義のため、snapshot/profile の混用拒否は未実装。
- 依存結果の stale 化（`mark_stale_runs`）は既存機能の確認のみで、本作業では変更していない。
- docs/91 の SolverTask/SolverResult の正式 schema・API のレビューは未実施。`contracts/schemas/solver-reachability-candidate.schema.json` は候補のまま。
- 独立レビュー、別 OS、実ブラウザ確認、外部ソルバーの性能測定は未実施。
