# 50章 §9.1 アドレス候補の参照カタログ

仕様基準 `89f94d3`、実行時 HEAD `be28f855f9895329e0606d478df5e281c4933d51`。Windows、Python 3.10.9。

```powershell
python -m unittest discover -s tests/unit -p test_address_scoped_catalog.py
python -m unittest discover -s tests/unit -p test_address_space_model.py
```

専用3件、既存18件成功。AddressSpace、Region、Translation、Access の既存検査を再利用し、重複 ID を参照解決前に除外する。要求 instance、原文 anchor、外部 target/mapping の版を照合する。外部カタログ未供給は未確認として返す。

接続箇所は `sael.core.address_scoped_catalog.address_catalog`。外部参照の実データ供給と独立受入は未実施。正式 schema は変更していない。
