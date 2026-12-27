# #347 RAS 組合せ探索

仕様根拠は docs/46 §9.3、基準は `main@89f94d3`、作業時 HEAD は
`b233fe713089629de1404b93c841e9ed5bd20cd4`。

専用 `sael.analysis.ras_exploration_registration.plan_ras_scope` は既存の
RAS 候補列挙、決定表、組合せ登録、探索 cursor を接続する。0/1/2/3+ bit、
data/check、read/write、同一 line の scrub/write、reset/復帰、通知 mask を扱う。
同時操作の優先規則や保証範囲を補完しない。

義務参照の存在と探索実施は別に保持する。義務に対応付けただけの候補も
未探索キューに残す。探索から取り除くには snapshot/profile/specVersion が
一致する探索記録の参照が必要。根拠付き対象外、未判定、未探索を区別する。
記録参照の内容の独立検証や RTL 実行は行わない。候補登録は PASS を意味しない。
保護構成が変わると旧 cursor を拒否する。

Windows、Python 3.10.9。
`python -m unittest discover -s tests/unit -p test_ras_exploration_registration_347.py -q`
は 5 件成功。
`python -m unittest discover -s tests/unit -p test_ras_contract_exploration.py -q`
は 12 件成功。全体試験は未実行。独立レビュー前の候補。
