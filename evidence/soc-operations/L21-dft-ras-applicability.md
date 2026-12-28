# L21 (#194, REM-052): DFT・RAS の適用性と故障記録の分離 — 再実行記録

基準: ブランチ gap2/c @ 98006e29 ｜ Python 3.10 / Windows 10 ｜ 2026-12-28

旧記録(issue/194 @ b3d228c, 2026-12-23)の「AT-04 は expected failure」「RAS の API ルート・ビューが無い」は現コードと合わないため訂正した。現在の状態は下表と未達・制限を参照。

## 区別

| 区分 | 内容 |
|---|---|
| 期待値（手書きオラクル） | tests/acceptance/test_ras_contract_acceptance.py の拡張Hamming(8,4)符号器、tests/acceptance/test_dft_contract_acceptance.py の手計数 |
| 対象外 | DFT: `not_applicable` は根拠(reason)なしで candidate に付与すると ValueError（49-AT-03）。RAS: 理由と原文anchorを持つ除外記録だけ `not_applicable`（候補登録は `ras_exploration`、実入口 `/api/ras` は FaultInjection の outOfScope で同じ根拠規則）、他は `not_explored` / `unknown`（46-AT-03） |
| 未実施 | 探索候補の `unexplored`、`not_run` |
| 検出（故障注入） | UNASSIGNED_MEMORY, MODE_NOT_EXCLUSIVE, TARGET_NOT_PROTECTED, DUPLICATE_BIT_POSITION, INJECTION_OBSERVATION_MISMATCH |

## コマンドと結果

| コマンド | 結果 |
|---|---|
| `python -m unittest discover -s tests -p test_dft_contract_acceptance.py` | 13 tests OK（expectedFailure なし） |
| `python -m unittest discover -s tests -p test_ras_contract_acceptance.py` | 16 tests OK (expected failures=1: 46-AT-04 navigate route) |
| `python -m unittest discover -s tests -p test_ras_scoped_acceptance.py` | 10 tests OK |
| `python -m unittest discover -s tests -p test_ras_contract.py` | 23 tests OK |
| `python -m unittest discover -s tests -p test_ras_guarantee_scope.py` | 3 tests OK |
| `python -m unittest discover -s tests/unit -p test_ras_record_analysis.py` | 4 tests OK |
| `python -m unittest discover -s tests/unit -p test_ras_contract_model.py` | 18 tests OK |
| `python -m unittest discover -s tests/unit -p test_ras_contract_view.py` | 14 tests OK |
| `python -m unittest discover -s tests/unit -p test_ras_contract_integration.py` | 11 tests OK（修正前は `test_unknown_candidate_keeps_explicit_obligation_ref` が KeyError） |
| `python -m unittest discover -s tests/unit -p test_ras_contract_exploration.py` | 12 tests OK |
| `python -m unittest discover -s tests/unit -p test_ras_exploration_registration_347.py` | 5 tests OK |
| `python -m unittest discover -s tests/unit -p test_performance_contract_exploration.py` | 23 tests OK（coverage_report の RAS 写像変更の回帰確認） |
| `python -m unittest discover -s tests/unit -p test_chiplet_contract_exploration.py` | 13 tests OK（同上） |
| `python -m unittest discover -s tests/unit -p test_address_space_exploration.py` | 14 tests OK（同上） |
| `python -m unittest discover -s tests/unit -p test_dft_contract_exploration.py` | 17 tests OK |
| `node tests/ras_contract.test.mjs` | ras contract gui ok |
| `node tests/dft-contract.test.mjs` | 7 pass, 0 fail |

## 未達・制限

- 46-AT-04（GUI でのソース↔RTL/パタン双方向遷移）: Core の `ras_view.navigate` / `reverse` は試験済み。`/api/ras/{snapshot}/navigate` は openapi に無く、expectedFailure で残す。RAS 画面の RTL/パタン移動は未実装。
- 未実装（仕様判断が必要）: 期待結果・実観測の供給元（docs/46 は「期待結果・実行証跡を比較」とだけ定め、入力の記録形式を定めていない）。DFT の「適用対象」状態の判定基準。Recovery・TestConstraint のレコード項目（docs/46・49 §2 は型名のみ）。RAS の実入口では観測を比較できず、訂正値・syndrome・通知・ログは unknown のまま。
- 未達（ブラウザ・UI）: 左右比較の選択同期と 36 章レビューへの移動（46/49 §5）。実ブラウザ未確認。
- 49-AT-04: `build_view` は明示された rtlAnchorRef / patternAnchorRef を通す（試験あり）。GUI 上の左右移動は実ブラウザで未確認。
- 実ブラウザ確認、実SoC・実EDA(ATPG/MBIST)出力での照合、独立レビュー、別OS実行は未実施。
- REM-052 は open のまま。
- docs/ と examples/ は変更していない。
