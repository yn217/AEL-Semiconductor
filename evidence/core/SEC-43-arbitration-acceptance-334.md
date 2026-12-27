# #334 Arbitration・Scheduling 受入試験

- 対象 docs/43 §7、§9.5。確認時 HEAD `f56b19ab`、Windows / Python 3.10.9。
- 隔離した仮の 3 requester 条件と手書き期待値を使用。ARB-D01〜D04 は正常と故障注入を対で比較し、D05 は公平性仮定不足と有限実行の扱いを確認する。
- 43-AT-01〜05 は境界、故障根拠、未定義等の区別、実 fixture の trace に基づく双方向 anchor 対応、版/profile の失効を確認する。
- `python -m unittest discover -s tests/acceptance -p test_arbitration_scoped_acceptance.py -v` は 10 件成功。skip / expectedFailure は追加していない。
- 43-AT-04 は Core 側の対応データを試験した。実ブラウザ GUI 操作は未確認。既存の旧受入試験には pattern anchor の expectedFailure が残る。製品 RTL の合否や独立受入を示さない。
