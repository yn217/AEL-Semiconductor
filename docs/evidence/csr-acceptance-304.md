# #304 / CSR受入fixture実行

基準 62146d70、Windows / Python 3.10。既存の隔離インメモリ受入試験を使用。
CSR-AT-01、CSR-D01〜D05の仕様由来の期待と、正常・故障対照を確認した。
固定契約JSONの not_run は設計記録として保持し、実行結果を上書きしない。

```powershell
$env:PYTHONPATH='src;.'
python -B -m unittest discover -s tests/acceptance -p test_register_map_acceptance.py
```

19件成功。GUIの双方向移動、実RTL/RAL、正式契約承認、独立受入は未検証。
既存試験を再利用し、同じoracleの二重実装を避けた。
