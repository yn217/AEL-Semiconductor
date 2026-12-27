# #317 40章 §8.3 クロック・リセット組合せ探索

専用 `src/sael/analysis/clock_reset_exploration_preview.py` は既存探索・33〜35登録・09義務対応を利用する。snapshot/profile/版を照合し、他版・他profile・廃止義務を対応対象から外してIDを返す。MTBFは既存の技術根拠検査を利用する。

## 実行

Windows / Python 3.10.9、基準 HEAD `ce30cbf596c6cd1aa2fcadf2a04ab4b8257bd9ec`。固定 S/P/v1、pulse幅最小10ns、刻み2ns。

| コマンド | 結果 |
| --- | --- |
| `python -m unittest discover -s tests/unit -p test_clock_reset_exploration_preview.py -v` | 2件成功。義務対応、旧版拒否、対象外と未知の区別、pulse境界、MTBF根拠不足を確認 |
| `python -m unittest discover -s tests/unit -p test_clock_reset_domain_exploration.py` | 13件成功 |
| `python -m unittest discover -s tests/unit -p test_clock_reset_pulse_boundaries.py` | 2件成功 |

生成結果は未検証候補。実クロック/CDC/RDC検証、実測MTBF、独立受入、全回帰は未実施。
