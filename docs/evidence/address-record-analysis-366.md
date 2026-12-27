# 50章 §9.2 アドレス候補の解析接続

仕様基準 `89f94d3`、実行時 HEAD `be28f855f9895329e0606d478df5e281c4933d51`。Windows、Python 3.10.9。

```powershell
python -m unittest discover -s tests/unit -p test_address_record_analysis.py
python -m unittest discover -s tests/unit -p test_address_space.py
```

専用4件、既存37件成功。候補カタログを既存半開区間・アクセス解析に接続し、隣接、跨ぎ、独立応答/副作用、未定義 decode、alias の mapping/offset、版違いを確認した。word 幅とエラー応答は現行 anchor 付き明示入力がある場合だけ使用する。

接続箇所は `sael.core.address_record_analysis.analyze_address_records`。Access と space の対応、word 幅、エラー規則の実データ供給、Viewer 接続、独立受入は未実施。規定の burst 列が必要な場合は既存 Core の unknown を保持する。
