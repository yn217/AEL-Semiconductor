# 48章 §9.1 性能候補の参照カタログ

仕様基準 `89f94d3`、実行時 HEAD `b233fe713089629de1404b93c841e9ed5bd20cd4`。Windows、Python 3.10.9。

```powershell
python -m unittest discover -s tests/unit -p test_performance_scoped_catalog.py
python -m unittest discover -s tests/unit -p test_performance_contract_model.py
```

専用4件、既存8件成功。Metric、Workload、MeasurementWindow、Measurement の既存型検査を再利用し、要求 instance と原文 anchor を照合する。別 instance、未解決 anchor、重複 ID の metric は測定を判定可能にしない。既知の小数とゼロは未知値と区別する。

接続箇所は `sael.core.performance_scoped_catalog.performance_catalog`。anchor catalog 未供給時は未確認とする。実測データ供給と独立受入は未実施。正式 schema は変更していない。
