# Clock/reset reference checks

#84 / REM-040 の候補解析に mode 別 clock 参照検査を追加しました。
`analyze_clock_reset_records` は対象 snapshot/profile の候補レコードと mode を入力とします。
却下済みレコードは解析から除外し、同じ clockRef の複数定義、対象 mode にない参照、
未記述の参照を diagnostics に返します。曖昧な clock 定義と未解決の ClockRelation は関係判定に使いません。
ResetDomain の対象 clock が未解決の場合は、外部の edge count があっても解除完了を確定しません。

参照は明示された `clockRef` のみを使用します。旧形式の信号名から clock を推測しません。
異なる instance に同じ clockRef がある場合は曖昧として扱います。実際の elaboration、CDC/RDC 安全性、
interface crossing の機能的保証はこの検査では証明しません。

再現は `python -B -m unittest discover -s tests/unit -p test_clock_reset_references.py` と
`python -B -m unittest discover -s tests/unit -p test_clock_reset_analysis_bridge.py` です。
入力はテスト内の合成候補レコードです。独立した実設計の受入は未実施です。
