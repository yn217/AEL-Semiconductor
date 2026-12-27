# #251 共通IR受入試験の実行記録

基準コミット `c8aca0d6`、Windows / Python 3.10.9。

```powershell
$env:PYTHONPATH="src"
python -B -m unittest discover -s tests/acceptance -p test_semiconductor_ir_acceptance.py
```

30件成功。既存の隔離fixtureと独立に記述された期待を再利用した。
IR-D01〜D08、SYS-89-01〜04の正常・故障対照を含む。
全体試験は AGENTS.md の制約に従い未実行。
独立レビューと正式な受入判断は未実施。
