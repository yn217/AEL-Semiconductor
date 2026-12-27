# #266 EXT-147 制限付き探索の候補証跡

## 対象

GFAST-X03、X07、X08、X17 の一部。既存の Trace Graph の不変索引と BFS を再利用する。固定 snapshot/profile と graph digest を要求し、入力順に依存しない digest と探索順を確認する。未完了の探索は totalEdges を null とする。

## 実行結果

Windows / Node.js v24.18.0

| コマンド | 結果 |
| --- | --- |
| `node tests/trace_graph_bounded_preview.test.mjs` | 成功。100 node 循環、3000 edge fanout、filter、node/edge 予算、旧版、未解決・不完全、重複 ID、入力順と変更分離を確認 |
| `node tests/trace_graph_exploration.test.mjs` | 成功。既存 BFS の関連回帰 |

合成データによる候補試験。深さは探索範囲の制約であり、範囲外の到達性は判定しない。既存 BFS の境界確認には探索走査とは別の上限がある。表示 UI、永続 cursor、権限拘束、状態付き探索、実 SoC 性能、正式 API/schema は対象外。候補モジュールは UI/API に接続していない。
