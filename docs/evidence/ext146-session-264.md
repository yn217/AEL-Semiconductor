# EXT-146 / #264 増分RTLセッション候補

Windows / Python 3.10。既存L1増分解析を固定入力で再利用し、全量解析の
canonical projectionとの照合、版の異なる結果の拒否、差異時のfull fallback、
下流stageの失効を確認した。

```powershell
$env:PYTHONPATH='src;.'
python -B -m unittest discover -s tests/unit -p test_ext146_incremental_session.py
python -B -m unittest discover -s tests/unit -p test_incremental_rtl.py
```

候補4件、既存7件成功。階層elaboration・実プリプロセッサの増分化と独立受入は未実施。
