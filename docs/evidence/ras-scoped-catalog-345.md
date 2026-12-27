# 46章 §9.1 RAS 候補の参照カタログ

仕様基準 `89f94d3`、実行時 HEAD `c4d9310fefd545ea8d9b81329847448b531fec65`。Windows、Python 3.10.9。

```powershell
python -m unittest discover -s tests/unit -p test_ras_scoped_catalog.py
python -m unittest discover -s tests/unit -p test_ras_contract_model.py
```

専用3件、既存18件成功。既存 Protection、FaultInjection、ErrorClass の検査を再利用し、protectedRefs、layoutRef、eventRef を別々の現行参照カタログで照合する。異版・重複 ID は解決せず、カタログ未提供は未確認として返す。保証 unknown は 0 に補完しない。

接続箇所は `sael.core.ras_scoped_catalog.ras_catalog`。外部参照カタログの実データ供給、独立受入は未実施。正式 schema は変更していない。
