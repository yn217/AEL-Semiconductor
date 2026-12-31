# GUI 受入試験の実行証跡

PASS の評価では、義務の `assertionOracle` に assertion ID と期待値を
JSON オブジェクトで定義する。例として `{"reject": false}` の場合、
実行レポートの該当義務には ID `reject`、expected と actual がともに
false の assertion を記録する。期待値は仕様と独立 fixture から定義し、
実行結果から生成しない。

レポートは義務ごとに oracle の全 ID を一度ずつ含める。値の型も照合する。
oracle が未定義、欠落、または不一致の場合、PASS は受入 Gate を通過しない。
oracle は義務集合のダイジェストに含まれるため、変更時は分母レビューを更新する。
