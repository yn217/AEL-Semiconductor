# 47章 §9.1 電力候補の参照カタログ

仕様基準 `89f94d3`、実行時 HEAD `b233fe713089629de1404b93c841e9ed5bd20cd4`。Windows、Python 3.10.9。

```powershell
python -m unittest discover -s tests/unit -p test_power_scoped_catalog.py
python -m unittest discover -s tests/unit -p test_power_contract_model.py
```

専用3件、既存18件成功。既存 PowerDomain、PowerState、PowerTransition、Isolation、Retention の検査を再利用し、供給・操作・境界・保持対象の参照を対応する現行カタログと照合する。別 layer、異版、重複参照を区別し、未供給の外部参照は未確認として返す。unknown と not_applicable は保持する。

接続箇所は `sael.core.power_scoped_catalog.power_catalog`。外部参照の実データ供給と独立受入は未実施。正式 schema は変更していない。
