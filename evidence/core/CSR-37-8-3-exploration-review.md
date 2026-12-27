# 37章 §8.3 / #302 CSR 組合せ探索レビュー候補

既存 `register_map_exploration.explore`、`register_csr_candidates`、`map_csr_candidates` を再利用する。専用 `register_exploration_review.py` は 33〜35 の候補と 09 の明示義務参照をまとめ、未探索・対象外・不足側・未定義期待を別表示する。候補登録は検証成功を意味しない。

固定 16bit CSR、profile `p`、仕様版 `v1`、義務 `OB1` を使用。hit のみで miss が不足する例、根拠付き対象外、未探索、存在しない義務、版・profile 不一致、snapshot を跨ぐ cursor を確認した。全 9 軸の既存候補と応答・field 更新・非対象 bit の別期待を利用する。

Windows 10 (10.0.19045)、Python 3.10.9 で以下が成功した。

```powershell
$env:PYTHONPATH='src;tests;.'
python -B -m unittest discover -s tests/unit -p test_register_exploration_review.py
python -B -m unittest discover -s tests/unit -p test_register_map_exploration.py
```

新規 3 件、既存 22 件。実 CSR の全組合せ探索、RTL 実行、義務の独立承認は未確認。仕様根拠のない競合優先順位は補完しない。
