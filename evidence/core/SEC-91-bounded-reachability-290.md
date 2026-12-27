# #290 91章 §8.4 有界到達性

既存の `solver_reachability.run_task` と有限領域の層別探索を再利用する専用候補 `src/sael/analysis/bounded_reachability_preview.py` を追加。生の sat/unsat 等を保持し、利用側へ witness / bounded_no_witness / unknown を返す。遷移は現状態と next_ 状態で明示し、欠落した遷移を補わない。

## 実行

Windows、Python 3.10.9、基準 HEAD `36e749ebd2a2549690822d229bde8d8ddcad7af6`。固定モデル S1/P1、clk、状態 0→1→2 の後に終端。

| コマンド | 結果 |
| --- | --- |
| `python -m unittest discover -s tests/unit -p test_bounded_reachability_preview.py -v` | 2件成功。短い終端経路、k=0、境界、不足初期/遷移、異版、取消を確認 |
| `python -m unittest discover -s tests/unit -p test_solver_reachability.py` | 84件成功。既存関連回帰 |

有限モデル内の有界判定のみ。RTL 実行証跡、無界証明、実 SAT/SMT バックエンド、正式 schema は対象外。独立受入と実モデル評価は未実施。
