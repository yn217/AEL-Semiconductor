# EXT-119 アクセス条件突合

#235 の固定入力を用いた静的比較。基準 HEAD `07e4c94b`、Windows、
Python 3.10.9。既存の登録モデルに任意の `accesses` を指定した場合だけ評価する。
HW レジスタの `accessConditions` は kinds、widthsBits、alignmentBytes、
allowedByteEnables、requiredConditions を持つ。FW 側は registerName、
kind、address、widthBits、byteEnable、conditions を明示する。
アドレスは解決済み byte 単位で、対象レジスタ先頭との一致を検査する。

```sh
python -B -m unittest discover -s tests/unit -p test_hwfw_access_conditions.py -v
python -B -m unittest discover -s tests/unit -p test_hwfw_view.py -v
python -B -m unittest discover -s tests/unit -p test_hwfw_consistency.py -v
```

4件、4件、8件成功。正常、条件不一致、欠落、未解決レジスタ、
read の byte enable 非適用、根拠分離を確認した。
固定入力はテスト内の合成 fixture。実 FW コンパイル、アドレス変換、
バス受理、RTL 動作、独立担当による実案件照合は未実施。
原文・RTL/RAL・操作タイムラインの版固定往復は別途確認を要する。
正式 schema/API/DDL、正本、FW 原本は変更していない。
