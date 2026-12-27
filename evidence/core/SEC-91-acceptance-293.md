# #293 91章 SAT/SMT・到達性の受入試験

Windows / Python 3.10.9、基準 HEAD `36e749ebd2a2549690822d229bde8d8ddcad7af6`。既存受入試験を利用し、契約 v0.19 の固定期待値を照合する専用実行器を追加した。結果と入力 SHA-256 は [実行記録](SEC-91-acceptance-run-293.json) に保存した。

| コマンド | 結果 |
| --- | --- |
| `python tools/solver91_acceptance_preview.py --output evidence/core/SEC-91-acceptance-run-293.json` | 固定6判定一致。D02/D03/D05/D06 |
| `python -m unittest discover -s tests/acceptance -p test_solver91_fixed_preview.py -v` | 1件成功 |
| `python -m unittest discover -s tests/acceptance -p test_solver_reachability_acceptance.py` | 31件成功。矛盾仮定、包含、版、取消、証跡保存・再現・改ざん拒否、正本保護、solver と実行証跡の分離を含む |

再生成時は未使用の出力パスを指定する。有限領域の既存実装を使用。実 SAT/SMT バックエンド、全テスト、独立レビューは未実施。固定 oracle は設計契約由来であり独立受入済みを意味しない。
