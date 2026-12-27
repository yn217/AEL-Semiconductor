# EXT-154 / #274 操作履歴の参照候補

Windows / Python 3.10。既存の履歴正規化とchain検査の結果を使用。
固定snapshotを一度索引化し、種別・対象を索引からページ表示する。
cursorはsnapshotとフィルタに束縛し、旧版・別フィルタを拒否する。
未知操作、旧レコード、失敗、入力診断を保持する。入力順を維持する。

```powershell
$env:PYTHONPATH='src;.'
python -B -m unittest discover -s tests/unit -p test_history_timeline_candidate.py
```

3件成功。ローカル記録の本人性・改ざん防止・復元・外部送信は保証しない。
GUI接続、永続監査、独立受入、採否決定は未実施。対象範囲は #107 で判断する。
