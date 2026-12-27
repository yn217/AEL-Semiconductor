# EXT-111 候補比較

#225 は #102 の採否レビュー待ち。MVP 受入には算入しない。
基準は `a20376e2`。契約候補は [v0.46](../cycle-accurate-temporal-contract.md)。
既存 [#28](https://github.com/yn217/AEL--Semiconductor/issues/28) は M2 の動作組合せを扱う。

テスト専用候補は既存 `interaction_cases.expectation_events` と
`event_order` を利用し、明示された domain、local edge、phase を記録する。
同じ edge の pre/sample/post と次 edge の pre を区別する。欠落、重複、
不正な座標は unknown とし、異 domain の edge 番号を比較しない。
絶対 tick は明示された文字列のみ保持する。時刻基準や位相間の対応は推定しない。

固定 fixture v0.46 対応の正常・異常対照を Windows、Python 3.10.9 で実行した。

```sh
python -B -m unittest discover -s tests/unit -p test_temporal_event_refs_candidate.py
python -B -m unittest discover -s tests/unit -p test_interaction_cases.py -k event_order
```

候補 3 件、既存順序検査 2 件が合格。製品コード、正本、API は未変更。
時間単位・原点、異 domain の対応、reset 方針、義務評価と対象段階、
承認権限は #102 での判断待ち。独立レビューと製品受入は未実施。
