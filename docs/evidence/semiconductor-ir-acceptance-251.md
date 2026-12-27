# 共通IR受入試験

対象は docs/89 の IR-D01〜D08 と SYS-89-01〜04。隔離した一時ディレクトリの RTL と固定期待値を使用する。正本の RTL は変更しない。

## 実行記録

- 基準コミット `12c04e8a758ee5a89f5e76f0e89aaaac9d0b5db7`
- Windows 10.0.19045、Python 3.10.9、pyslang 11.0.0
- `PYTHONPATH=src python -B -m unittest discover -s tests/acceptance -p test_semiconductor_ir_acceptance.py`
- 30件実行、成功。PowerShell では `$env:PYTHONPATH='src'` を設定してから実行。

正常・故障対照に加え、版混用、公開失敗・中断、未実行記録を確認した。独立した人手受入と実製品全体の検証は未実施。
