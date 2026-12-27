# #287 / 91 §8.1 Solver対象

既存 solver_target に承認済み宣言・仮定と現行snapshot/profileの照合を追加した。
承認IDは信頼された呼出側から受け取る。未承認や範囲違いは判定しない。
Bool/Int/Bitsの型分類は既存ゲートを利用し、4-state・動的関数を拒否する。
有限列挙を超えるsolver製品選定は行わない。

Windows / Python 3.10。固定fixtureで境界、版違い、自己申告承認を確認。

```powershell
$env:PYTHONPATH='src;.'
python -B -m unittest discover -s tests/unit -p test_solver_admission.py
```

4件成功。正式schema統合、承認権限の実接続、独立受入は未実施。
