# EXT-128 有限閉包プレビュー

#243 の限定実装。Windows / Python 3.10.9、基準 HEAD `07e4c94b`。
既存の `run_reachability` に続き、有限状態の到達集合を列挙して
全後続が集合内にある場合のみ `unreachable_proven_scoped` を返す。
深さ上限で新しい後続が残れば `bounded_no_witness`。
空初期集合、未定義遷移、未承認仮定、予算切れを区別する。
仮定と bound の anchor、入力 digest、閉包版を保持する。

```sh
python -B -m unittest discover -s tests/unit -p test_reachability_closure_preview.py -v
python -B -m unittest discover -s tests/unit -p test_ext128_reachability.py -v
```

新規3件、既存11件成功。固定有限モデルで到達、上限内未到達、
閉包内非到達、timeout、unknown を確認。独立証明検査、実モデル評価、
RTL、除外承認は未実施。閉包検査の列挙予算は元の有界探索と別に
resourceLimit を適用し、経過時間は呼出し開始から計測する。
共有 UI/API、正式 schema、正本は変更していない。
