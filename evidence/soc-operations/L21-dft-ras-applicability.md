# L21 (#194, REM-052): DFT・RAS の適用性と故障記録の分離 — 再実行記録

基準: ブランチ issue/194 @ b3d228c ｜ Python / Windows 10 ｜ 2026-12-23

新規の製品コード変更はなし。既存実装と隔離fixtureの受入試験を再実行した記録。

## 区別

| 区分 | 内容 |
|---|---|
| 期待値（手書きオラクル） | tests/test_ras_contract_acceptance.py の拡張Hamming(8,4)符号器、tests/test_dft_contract_acceptance.py の手計数 EXPECTED_FAMILY_COUNTS |
| 対象外 | DFT: `not_applicable` は根拠(reason)なしで candidate に付与すると ValueError（49-AT-03）。RAS: 除外記録のみ `not_applicable`、他は `not_explored` / `unknown`（46-AT-03） |
| 未実施 | 探索候補の `unexplored`、`not_run` |
| 検出（故障注入） | UNASSIGNED_MEMORY, MODE_NOT_EXCLUSIVE, TARGET_NOT_PROTECTED, DUPLICATE_BIT_POSITION, INJECTION_OBSERVATION_MISMATCH |

## コマンドと結果

| コマンド | 結果 |
|---|---|
| `python -m unittest discover -s tests -p test_dft_contract_acceptance.py` | 12 tests OK (expected failures=1: 49-AT-04 RTL/パタン移動) |
| `python tests/test_ras_contract_acceptance.py` | 11 tests OK (expected failures=1: 46-AT-04) |
| `python tests/test_dft_contract_acceptance.py`（gap2/c 側の記録） | 10 tests OK (expected failures=1: 49-AT-04) |
| `python -m unittest discover -s tests -p test_ras_contract_acceptance.py`（gap2/c 側の記録） | 16 tests OK (expected failures=1: 46-AT-04) |
| `python tests/test_dft_contract.py` | 18 tests OK |
| `python tests/test_ras_contract.py` | 21 tests OK |
| `python tests/test_dft_contract_exploration.py` | 7 tests OK |
| `python tests/test_ras_contract_exploration.py` | 9 tests OK |

## 未達・制限

- 上の表はマージ前の各ブランチでの記録で、マージ後には再実行していない。受入試験は現在 `tests/acceptance/` にあり、定義数は DFT 13件、RAS 16件（ソース上の数）。
- 49-AT-04 のうちRTL/検証パタンへの移動は未実装（候補契約にRTL/パタンanchorの項目が無い。docs/49 は抽出・計画を別記録と定めるが項目名は未定）。原文への移動は既存の選択行ボタンで可能。expectedFailure で残す。
- 46-AT-04（GUI でのソース↔RTL/パタン双方向遷移）は未実装。RAS の API ルート・ビューが無い。
- 実SoC・実EDA(ATPG/MBIST)出力での照合、独立レビュー、別OS実行は未実施。REM-052 は open のまま。
- docs/ は変更していない。矛盾は検出していない。
