# #342 割込み組合せ探索

仕様根拠は docs/45 §9.3、基準は `main@89f94d3`、作業時 HEAD は
`b233fe713089629de1404b93c841e9ed5bd20cd4`。

専用 `sael.analysis.interrupt_interaction_plan.plan_interrupt_interactions` は
既存の探索候補と決定表 ID、義務対応、探索 cursor を接続する。
event×mask、event×clear、unmask×pending、複数 source、level 継続、
reset×発生の候補に加え、単一 source の入力ビット組合せを登録する。
pending、IRQ、cause、他 source 保持の期待は独立に保持する。
未記述の期待は unknown とし、明示された根拠のない値を確定しない。
別 snapshot/profile の source は除外理由を返す。

33 の行、34 の組合せ情報、35 の版固定ページと cursor、09 の明示的な
義務参照を返す。対象外と未探索を区別し、登録を実行や PASS と扱わない。
入力ビットの全組合せは到達可能性を保証しない。

Windows、Python 3.10.9。
`python -m unittest discover -s tests/unit -p test_interrupt_interaction_plan_342.py -v`
は 4 件成功。
`python -m unittest discover -s tests/unit -p test_interrupt_contract_exploration.py -q`
は 24 件成功。全体試験は未実行。独立レビュー前の候補。
