# REM-034 実行記録（SAT/SMT・有界到達性・仮定）

対象イシュー: #80（親 #32 / 全体 #13）。段階: M3。候補実装であり、正式採用・独立受入を示さない。

## 対象版
- 基点コミット: acfe523d（gap2/a）。本記録を含むコミットが変更を追加する。
- 有限領域エンジン: `bounded_solver.SOLVER_VERSION = enum-1`。
- 到達性・run_task 契約: `src/sael/analysis/solver_reachability.py`。
- ゲート: `src/sael/analysis/solver_target.py`（`classify_task`）。
- 正式アダプター候補（z3）: `formal_solver.py`。製品経路には未接続。

## 入出力
- 入力: SolverTask（id, kind, snapshotId, profileId, modelDigest, queryExprRef, assumptions, timeoutMs, resourceLimit, adapterVersion）と、exprRef から式本文への表、modelDigest からモデルへの表。
- 出力: SolverResult（status, scope, assumptionStatus, witness, diagnostics, inputDigest, solverVersion, reproduction）。`lane=solver`、`executionEvidence=False`。

## 再現コマンド（実行結果）
- `python -m unittest discover -s tests -p test_solver_reachability_acceptance.py`: 31 件 OK。
- `python -m unittest discover -s tests -p test_solver_reachability.py`: 83 件 OK。
- `python -m unittest discover -s tests -p test_solver_reachability_model.py`: 17 件 OK。
- `python -m unittest discover -s tests -p test_solver_result_cases.py`: 1 件 OK。
- `python -m unittest discover -s tests -p test_solver_reachability_exploration.py`: 12 件 OK。
- `python -m unittest discover -s tests -p test_bounded_solver.py`: 23 件 OK。

## 確認できたこと
- 3 条件 overlap（`x < 4`, `x < 2`, `x > 5`）は `run_task` で `sat` になり、`WITNESS_MODEL_MISMATCH` は出ない。現行の `validate_witness` は組の判定を使う。
- 非対応演算（`x + 1 == 2`）は `run_task` でソルバー前にゲートされ `unsupported` を返す。
- `run_task` の結果は再現情報（reproduction）を持ち、`save_run` で保存でき、`replay` で再現する。改ざんされた結果は保存を拒否する。

## 未達・制限
- 正式SAT/SMTアダプター（z3）の製品経路への接続は未実施。docs/91 §8.1 は製品選定を実測後としており、実測は行っていない。z3 の実行はこの環境で未確認。
- `expectation_conflict` は docs/91 §8.2 の SolverTask kind 一覧にないため、`run_task` 経路には追加していない（仕様判断が必要）。
- `invariant_bounded` の意味（不変条件の判定規則）は docs/91 に定義がないため未実装。現状は `unsupported` を返す。
- 仕様に無い規則は作っていない。モデルに snapshotId/profileId が無い場合の扱いは仕様で未定義のため、照合は行わない。
- 独立レビュー、別OS、実ブラウザ確認、外部ソルバーの実測は未実施。
- 版変更時の保存済み run の stale 化（`mark_stale_runs`）は既存機能を確認したのみで、本作業では変更していない。
