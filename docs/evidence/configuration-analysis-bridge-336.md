# 44章 §9.2 構成候補の解析接続

仕様基準 `89f94d3`、実行時 HEAD `ebe36de2bd3b2188babff78b70bac01895a074a2`。Windows、Python 3.10.9。

```powershell
python -m unittest discover -s tests/unit -p test_configuration_analysis_bridge.py
python -m unittest discover -s tests/unit -p test_configuration_catalog_335.py
```

専用5件、既存5件成功。候補カタログの型・依存・既定値・プロファイル指定を既存解析へ接続した。明示 unknown override は既定値に戻さず、型不一致は非法、異版の述語と未解決 anchor は未判定とした。制約の理由文を実行式に流用しない。

接続箇所は `sael.core.configuration_analysis_bridge.resolve_configuration_records`。型 ID と式の現行版対応表を呼出側が供給する。幅、空間率、active instance 比較は既存解析を使用する。実 frontend、実データの対応表、Viewer 接続、独立受入は未実施。
