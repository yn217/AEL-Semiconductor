# 45章 §9.1 割込み候補の参照カタログ

仕様基準 `89f94d3`、実行時 HEAD `c4d9310fefd545ea8d9b81329847448b531fec65`。Windows、Python 3.10.9。

```powershell
python -m unittest discover -s tests/unit -p test_interrupt_scoped_catalog.py
python -m unittest discover -s tests/unit -p test_interrupt_contract_model.py
python -m unittest discover -s tests/unit -p test_interrupt_reference_scope.py
```

専用3件、既存31件と2件成功。既存候補型・参照検査を使用し、domain、priority、destination、domain crossing の外部参照は対応する現行カタログだけで解決する。異 profile、重複、別フィールドの参照は解決しない。unknown、undefined、notApplicable は区別して返す。

接続箇所は `sael.core.interrupt_scoped_catalog.interrupt_catalog`。外部参照カタログの実データ供給と独立受入は未実施。候補を承認済みに昇格しない。正式 schema は変更していない。
