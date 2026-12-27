# EXT-153 / #271 固定レビュー出力の候補確認

既存 `sael.review.review_export` の pack/render/reconcile を再利用した。専用候補 `fixed_export_reconciliation.check_fixed_export` は CSV の重複行も検出する。既存出力形式、承認状態、原本は変更しない。

固定対象は `examples/sync_fifo` の `REQ-FIFO-003-A`、要求版 1、profile `default`。取得時の snapshot は `89fd74236af1b51da003ee82d41561330d173f5808fd65a9c48cada785538600`。JSON と CSV の要求・trace・検証・coverage・未解決 ID を既存照合器で突合する。出力成功 `generated` と承認 `not_approved_by_export` を分離して確認した。

正常対照は一致。未解決行欠落、重複行、要求版変更、snapshot 変更の対照は不一致。Windows 10 (10.0.19045)、Python 3.10.9 で以下が成功した。

```powershell
$env:PYTHONPATH='src;tests;.'
python -B -m unittest discover -s tests/unit -p test_fixed_export_reconciliation.py
python -B -m unittest discover -s tests/unit -p test_review_export.py
```

新規 3 件、既存 6 件。ID 集合と版の照合を対象とする。全形式の検証、出力権限、機密除外、独立受入は未確認。採否および製品統合の判断は親 Issue に残す。
