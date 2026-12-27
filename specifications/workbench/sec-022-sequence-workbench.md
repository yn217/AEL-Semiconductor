# SEC-022 動作シーケンス Workbench

実行台帳の「動作シーケンス探索」で、原文根拠付き仕様をプレビュー、保存する。別担当者が digest を指定して承認後、チャンク単位で生成・再開する。選択したイベントの原文根拠は時系列表示から開ける。

```json
{
  "evidence": [{"id":"E1","occurrenceId":"O1","start":0,"quote":"Reset中はWriteを受理しない"}],
  "events": [{"id":"write","clockDomain":"clk","evidenceRefs":["E1"]},
             {"id":"reset","clockDomain":"clk","evidenceRefs":["E1"]}],
  "observations": [{"id":"accept","atKind":"write","target":"write_accept","evidenceRefs":["E1"]}],
  "rules": [{"id":"R1","observationId":"accept","origin":"EXPLICIT","value":0,
             "when":[{"kind":"reset","offset":0}],"evidenceRefs":["E1"]}],
  "orderingConstraints": [],
  "policy": {"mode":"EVENT_INSERTION","events":["write"],"insertEvents":["reset"],"evidenceRefs":["E1"]}
}
```

例の ID と引用は実際の原文に置き換える。`offset` は同じ clock domain の cycle 差を示す。`sameTransaction` と `sameSample` を指定した場合、識別情報が不足すれば UNKNOWN とする。異なる domain の cycle を直接比較しない。

生成方式は `BASELINE`、`ORDER_PERMUTATION`、`EVENT_INSERTION`、`INTERVAL_BOUNDARY`、`REPETITION`、`INTERLEAVING`、`STATE_PATH`、`TRANSITION_PAIR`、`BOUNDED_EXHAUSTIVE`、`USER_SELECTED`、`SYMBOLIC` を受け付ける。`SYMBOLIC` は境界を未探索 frontier として保存する。状態経路は宣言された遷移候補の列であり、guard の到達性証明を行わない。

イベントの `shape` は `PULSE`、`LEVEL`、`UNKNOWN`。パルスには `durationCycles`、レベルには `value` が必要。表示は刺激候補であり、観測結果やシミュレーション波形は別途必要となる。未指定時刻は部分順序として表示する。順序制約の `role` は刺激と応答を区別し、違反候補を保持する。探索上限で未検査の対も残す。
