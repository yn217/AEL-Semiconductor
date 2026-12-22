# REM-052 実績記録: 性能/電力/DFT/RAS/Chiplet/Coherency

対象リポジトリ版: `d31bb37`（issue/96 作業開始時点）｜ Python 3.10.9 / Windows 10 ｜ 日付 2026-12-22

この記録は既存の契約モジュールの単体試験を再実行した結果の整理。独立受入・正式採用・実SoC評価ではない。

## 区別（混同しないこと）

| 種別 | 内容 |
|---|---|
| 設計案（仕様） | docs/46〜49, 52, 53 の契約記述。実装済みを意味しない |
| 製品コードの一部 | 下表のモジュール。入力は試験内の固定データ／契約JSON。実SoC・実EDA出力は入力にしていない |
| 限られたEDA CSV | docs/25 と eda_report.py の取り込み。電力・性能の実測値の正当性は検証していない |
| 参照実装・独立受入 | 該当なし（未実施） |

## 再現コマンドと結果（リポジトリ直下で実行、全て OK）

| 領域 | コード | コマンド | 結果 |
|---|---|---|---|
| RAS | ras_contract.py | `python tests/test_ras_contract.py` | 12 tests OK |
| RAS | ras_exploration.py | `python tests/test_ras_contract_exploration.py` / `python tests/test_ras_contract_model.py` | 9 / 9 OK |
| 電力 | power_contract.py, power_exploration.py | `python tests/test_power_contract_exploration.py` / `python tests/test_power_contract_model.py` | 8 / 9 OK |
| 性能 | performance_*.py | `python tests/test_performance_contract_exploration.py` / `..._model.py` / `..._view.py` / `python tests/test_performance_summary.py` | 5 / 8 / 7 / 4 OK |
| DFT | dft_contract.py, dft_contract_exploration.py | `python tests/test_dft_contract.py` / `python tests/test_dft_contract_exploration.py` | 7 / 7 OK |
| Coherency | coherency_*.py | `python tests/test_coherency_contract.py` / `..._exploration.py` / `..._view.py` | 10 / 9 / 6 OK |
| Chiplet | chiplet_*.py | `python tests/test_chiplet_contract.py` / `python tests/test_chiplet_contract_exploration.py` | 12 / 8 OK |

## 未対応範囲（REM-052 は open のまま）

- 実SoC・複合SoCの性能/電力/DFT/RAS/Chiplet/Coherency の実測はない。上記は契約モデルの固定入力試験のみ。
- 実EDA生レポート（商用電力解析・ATPG・性能計測）の入力と結果照合は未実施。
- 4 IP（async FIFO, AXI arbiter, L2 MSHR, NoC credit）の個別受入後の統合（REM-051）に依存。
- ブラウザ上の表示確認、独立レビュー、別OS実行は未実施。
