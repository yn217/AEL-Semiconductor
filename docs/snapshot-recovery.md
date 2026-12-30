# Snapshot recovery / 索引の中断復旧

Inspect a project-relative index without modifying it.

```text
python sael.py --project <project> snapshot-recover <relative-index>
```

Stop the Workbench and any older index builders before applying recovery.
The command acquires the index switch lock and quarantines the abandoned staging
files and build marker. Published and previous databases remain in place.

```text
python sael.py --project <project> snapshot-recover <relative-index> --apply --workbench-stopped
```

Rebuild with `index --snapshot-db <relative-index>` after reviewing the result.
Quarantined files remain available for inspection.

## 日本語

最初のコマンドで状態を確認します。適用前に Workbench と旧版の索引作成処理を停止してください。
適用時は切替ロックを取得し、未公開の作業ファイルと中断マーカーを隔離します。
公開済み・前版の DB は保持します。結果を確認してから再索引してください。
