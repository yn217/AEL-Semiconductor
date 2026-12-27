# EXT-140 / #258、EXT-141 / #260、EXT-143 / #262

Windows / Python 3.10。固定fixtureによる採用前候補の確認。

- #258 ローカルSQLiteのdispatch/commit境界、重複結果、衝突、明示再試行を確認。外部呼出しの exactly-once は保証しない。
- #260 候補履歴から競合レビュー資料を作成。過去の承認を保持し、自動承認しない。
- #262 使用した原文・検索範囲・ログの版を候補に固定し、変更時の再評価に既存判定を利用。

```powershell
$env:PYTHONPATH='src;.'
python -B -m unittest discover -s tests/unit -p test_ai_task_dispatch_recovery.py
python -B -m unittest discover -s tests/unit -p test_ext141_conflict_packet.py
python -B -m unittest discover -s tests/unit -p test_ai_context_dependency_trace.py
```

候補試験は成功。#262 の既存 context staleness 8件も成功。
製品経路への統合、独立受入、権限と採否の確定は未実施。
既存 conflict review 回帰の一部は policy 未設定 fixture により失敗し、新候補とは独立した修正が必要。
