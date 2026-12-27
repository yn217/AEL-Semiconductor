# #286 式評価の受入証跡

Windows / Python 3.10.9。基準 SHA は実行時 HEAD `6cd34cbc9ae43ce58ac796149c6391297ef59ccb`。固定 oracle は `tests/contracts/analysis-engine-cases.json` v0.19。生成結果と oracle の SHA-256、入力 digest、環境、コマンドは [実行記録](EXT-90-acceptance-run-286.json) に保存した。

| コマンド | 結果 |
| --- | --- |
| `python tools/expr90_acceptance_evidence.py --output evidence/core/EXT-90-acceptance-run-286.json` | 固定式 oracle 8/8 一致 |
| `python -m unittest discover -s tests/acceptance -p test_expr90_evidence_storage.py -v` | 2件成功。隔離仕様ファイル・SQLite のバイト不変、既存出力上書き拒否、未実行 not_run |
| `python -m unittest discover -s tests/acceptance -p test_expression_engine_acceptance.py` | 70件成功 |

証跡の再生成は未使用の出力パスを指定する。既存ファイルは上書きしない。取消は現行実装の cancelled として試験した。docs/90 §8.2 の論理型には cancelled が含まれず、正式な型対応は契約レビューが必要。製品 DB 統合、独立受入、全テストは未実施。
