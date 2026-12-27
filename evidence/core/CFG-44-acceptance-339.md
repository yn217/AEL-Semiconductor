# #339 Configuration 受入 fixture

仕様根拠は docs/44 §7、§9.5。課題基準は `main@89f94d3`。
作業時 HEAD は `ebe36de2bd3b2188babff78b70bac01895a074a2`。
固定期待値は `tests/fixtures/configuration_acceptance_339.json`、
試験は `tests/unit/test_configuration_acceptance_339.py`。

| ID | 確認 |
| --- | --- |
| AT-01 / D01 / D02 / D03 | DEPTH 1、3、5、16 の幅 1、2、3、4 と 0、17 の非法 |
| AT-02 | 制約の故障注入、理由、未解決の述語 |
| AT-03 / D04 | 未定義、合法未実施、対象外の区別 |
| AT-04 | Viewer の明示 anchor 選択と逆引き、欠落 anchor |
| AT-05 | profile/snapshot 変更と古い構成 digest の証跡除外 |
| D05 | 循環経路の診断と値を作らない動作 |

Windows、Python 3.10.9、Node v24.18.0。
`python -m unittest discover -s tests/unit -p test_configuration_acceptance_339.py -q`
は 6 件成功。
`python -m unittest discover -s tests/acceptance -p test_configuration_contract_acceptance.py -q`
は 37 件成功。既存の AT-04 expectedFailure は実際の anchor 解決試験に置換した。
Node 試験は Viewer の行モデルと anchor 解決を検査する。
実ブラウザでの原文/RTL/検証パタン往復は未確認。全体試験は未実行。
独立レビュー前の候補。
