# SEC-021 条件組合せ Workbench

計画タスクを選択して実行台帳を開き、「条件組合せ探索」から操作する。仕様のプレビューと保存後、別担当者が digest を指定して承認する。生成操作は次のチャンクを処理し、同じ仕様と方針で再開できる。原文根拠は現在のスコープの identity 台帳に照合する。

仕様入力の主要項目は次のとおり。ID と引用は実際の原文に置き換える。

```json
{
  "evidence": [{"id":"E1","occurrenceId":"O1","start":0,"quote":"Reset中はWriteを受理しない"}],
  "domains": [{"id":"reset","type":"bool","evidenceRefs":["E1"]}],
  "targets": ["write_accept"],
  "requirements": [{"id":"R1","guard":{"var":"reset"},"effects":{"write_accept":0},
                    "resource":"fifo","time":"current","origin":"EXPLICIT","evidenceRefs":["E1"]}],
  "constraints": [],
  "generationPolicy": {"mode":"EXHAUSTIVE"}
}
```

`EXHAUSTIVE` は有限値の直積を分割生成する。整数は端点と明示閾値の隣接値を代表値として扱い、区間全体の証明にはしない。`BOUNDARY` も代表値を使用する。`PAIRWISE` と `T_WISE` は `seed`、後者は `strength` を指定する。制約適用前の値組合せの被覆であり、到達性は未検査。

`RESOURCE_CONFLICT` は現在の承認済みグラフの digest と共有資源のグループを指定する。グループ外の変数は未指定として評価する。`maxOrder` を超える組合せは frontier に残る。`USER_SELECTED` は `rows` に完全な割当を指定する。

`CONDITION_PARTITION` と `SYMBOLIC` は Boolean guard の決定図を構築する。表示行は領域の代表値であり、`fixed` と `representedRows` が領域を表す。状態数と領域数の上限で残った frontier を保存する。上限を変更する場合は新しい仕様を承認する。

条件は `var`、`eq`、`not`、`and`、`or`、`const` の AST を使用する。型、階層、単位、clock、観測時点、仮定は domain に保持できる。未指定値を推測しない。`INFERRED` は正式な定義判定に使用しない。結果の定義候補、到達性、レビュー状態は独立している。
