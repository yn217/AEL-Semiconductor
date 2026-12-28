# #380 Chiplet data types and instance scope

基準 HEAD `be28f855`、Python 3.10.9。docs/53 §9.1 の既存候補型を基に、共通 `instancePath` を record.schema の形式（空でない文字列の配列）で全4型に要求する候補 schema を追加した。既存候補と正式 schema は変更していない。

`sael.source.chiplet_instance_loader_380.load_chiplet_instances` は候補を検査し、既存ローダーの版/profile・重複・参照検査を再利用する。元レコードの instance を保持する。

```text
python -m unittest discover -s tests/unit -p test_chiplet_instance_loader_380.py
Ran 3 tests
OK
```

全型の instance 必須・形式、版/profile 不一致、重複、未解決参照、幅の境界を確認。既存ローダーの切替は呼出側の接続が必要。instance の実在性は外部のインスタンス索引を渡していないため未確認。独立レビューは未実施。
