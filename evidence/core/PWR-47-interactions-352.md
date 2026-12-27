# #352 電力ドメイン組合せ探索

仕様根拠は docs/47 §9.3。基準は `main@89f94d3`、作業時 HEAD は
`b233fe713089629de1404b93c841e9ed5bd20cd4`。

専用 `sael.analysis.power_interaction_registration.plan_power_scope` は
既存の電力候補列挙、決定表 ID、義務対応を利用する。on/off/retention/transition、
要求×遮断、wake×reset、save×write、restore×受付、isolation×境界出力を扱う。
33 の候補、34 の交差候補、35 の版固定ページを返す。09 の義務は
profile/snapshot 一致の有効な明示参照のみを使用する。

未定義は未判定としてキューに残す。対象外には版/profile/snapshot が一致する
根拠付き除外を要求する。探索記録と義務リンクは別に扱い、旧版の探索記録は
stale とする。候補登録は検証実行や PASS を意味しない。
実際の UPF/RTL 動作や順序の未記述部分は評価していない。

Windows、Python 3.10.9。
`python -m unittest discover -s tests/unit -p test_power_interaction_registration_352.py -q`
は 4 件成功。
`python -m unittest discover -s tests/unit -p test_power_contract_exploration.py -q`
は 27 件成功。全体試験は未実行。独立レビュー前の候補。
