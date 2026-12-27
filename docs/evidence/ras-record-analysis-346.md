# 46章 §9.2 RAS 候補解析の接続

仕様基準 `89f94d3`、実行時 HEAD `b233fe713089629de1404b93c841e9ed5bd20cd4`。Windows、Python 3.10.9。

```powershell
python -m unittest discover -s tests/unit -p test_ras_record_analysis.py
python -m unittest discover -s tests/unit -p test_ras_contract.py
```

専用4件、既存23件成功。候補型の Protection と FaultInjection を既存 Core 判定へ渡し、明示された注入点、layout、期待値の版と anchor を確認する。訂正・通知・poison・IRQ 等を個別比較し、保証外、異版観測、未認識 syndrome 分類を合格にしない。

接続箇所は `sael.core.ras_record_analysis.analyze_ras_records`。実データの参照カタログと期待値供給、Viewer 接続、独立受入は未実施。コード種別から保証を推定しない。
