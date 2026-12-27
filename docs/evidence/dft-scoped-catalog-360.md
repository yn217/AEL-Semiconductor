# 49章 §9.1 DFT 候補の参照カタログ

仕様基準 `89f94d3`、実行時 HEAD `b233fe713089629de1404b93c841e9ed5bd20cd4`。Windows、Python 3.10.9。

```powershell
python -m unittest discover -s tests/unit -p test_dft_scoped_catalog.py
python -m unittest discover -s tests/unit -p test_dft_contract_model.py
```

専用3件、既存16件成功。TestMode、ScanChain、MemoryTest の既存型検査へ現行版の参照カタログを渡す。異版の要素、重複 mode ID は解決せず、カタログ未供給は未確認、unknown は未知値として保持する。

接続箇所は `sael.core.dft_scoped_catalog.dft_catalog`。実データの参照カタログ供給と独立受入は未実施。正式 schema は変更していない。
