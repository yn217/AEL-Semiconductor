# 40章 §8.1 / #315 クロック・リセット型候補

既存 `clock_reset_model` と候補 schema を再利用する。専用 `clock_reset_bundle_review.py` は snapshot/profile、instancePath、原文 anchor、clock 関係・reset 対象・crossing 両端の明示参照を照合する。参照台帳が未提供の場合は未確認として残す。型の妥当性は CDC/RDC 安全性や承認を意味しない。

固定の ClockDomain、ClockRelation、ResetDomain、CrossingIntent を使用。正常、版/profile 不一致、重複 ID、不正段数、未解決端点/clock、台帳不足、入力コピー独立性を確認した。

実行時 HEAD `ce30cbf596c6cd1aa2fcadf2a04ab4b8257bd9ec`、基準 `main@89f94d3`。Windows 10 (10.0.19045)、Python 3.10.9。

```powershell
$env:PYTHONPATH='src;tests;.'
python -B -m unittest discover -s tests/unit -p test_clock_reset_bundle_review.py
python -B -m unittest discover -s tests/unit -p test_clock_reset_domain_model.py
```

新規 3 件、既存 7 件成功。実プロジェクトの参照確認、正式 schema 統合、CDC/RDC 安全性および独立受入は未確認。
