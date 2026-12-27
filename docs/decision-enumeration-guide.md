# 決定表の有限列挙

`decision-enumerate` は現行プロファイルの正本 DecisionTable を対象に、条件の直積をページ単位で登録します。ローカルの `.sael-workbench/decision-enumeration.sqlite` を明示的に作成します。既存の仕様・RTL・正本は変更しません。

```powershell
python sael.py --project PATH --profile default --format json decision-enumerate --table DT-FIFO --run-id RUN-001 --size 50
python sael.py --project PATH --profile default --format json decision-enumerate --table DT-FIFO --run-id RUN-001 --inspect --start 0 --size 50
```

同じ登録コマンドを再実行すると保存済み cursor から次のページを登録します。`progress.remaining` は未展開件数、`progress.items` は登録済み対象の状態です。`--inspect` は cursor を進めません。表示された `next` は登録済み範囲の次の開始位置です。

ページ登録と cursor 更新は同一トランザクションで行います。snapshot・profile・表の内容やレビューが変わった場合は旧 run を再利用せず、新しい run ID を使用します。列挙完了は評価・承認・検証完了を意味しません。対象は指定した表の有限条件空間に限り、他の表や動作組合せの探索完了を示しません。

保存には候補キュー DDL を使用します。正式な DB 移行や Workbench の探索実行への統合は別途レビューが必要です。対象試験は `python -B -m unittest discover -s tests/unit -p test_decision_enumeration.py` です。
