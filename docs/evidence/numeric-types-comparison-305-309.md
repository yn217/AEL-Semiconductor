# #305 / #309 数値契約型と受入比較

既存 datapath_numeric_model の候補型・schema・参照検査を再利用。
非オブジェクトの入力を current records へ通さず拒否する。
NUM-AT-07 は明示した同一操作・版・sample・format・入力digestの
整数観測を比較し、原文参照を両方向に返す。欠落・異版は unknown。

Windows / Python 3.10。

```powershell
$env:PYTHONPATH='src;.'
python -B -m unittest discover -s tests/unit -p test_datapath_numeric_scope_boundary.py
python -B -m unittest discover -s tests/acceptance -p test_datapath_numeric_acceptance.py -k bidirectional
```

対象3件と新しい比較1件成功。既存受入33件の初回実行ではAT-07が
expectedFailureだったため、比較実装と実値の正常・不一致・異版試験に置換。
実RTL抽出・数学的等価証明・独立受入は未実施。
