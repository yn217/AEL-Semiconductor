# #324 FSM 受入 fixture

仕様根拠は docs/41 §7、§9.5。基準は `main@89f94d3`、
作業時 HEAD は `f56b19ab9816b19879066db71ffea3185e0a49bc`。
独立した期待値を `tests/unit/test_fsm_acceptance_324.py` に記述した。
既存 `tests/acceptance/test_fsm_contract_acceptance.py` と併用する。

| ID | 確認 |
| --- | --- |
| AT-01 / AT-02 / D01 | start/reset の同時成立、根拠付き優先規則と根拠欠落 |
| AT-03 / D02 | 保持規則あり・なし、入力領域未判定 |
| D03 | 一意符号と重複符号 |
| D04 | 初期状態から到達不能と初期状態未定義 |
| D05 | 自己遷移の状態保持と出力副作用、未記述の副作用 |
| AT-04 | 図/RTL/SVA の逆引き、欠落リンク、Viewer の選択と配置変更 |
| AT-05 | snapshot/profile 変更と未結合の証跡 |

Windows、Python 3.10.9、Node v24.18.0。
`python -m unittest discover -s tests/unit -p test_fsm_acceptance_324.py -v`
は 8 件成功。pytest は未導入。全体試験は未実行。
AT-04 の実ブラウザでの往復は未確認。独立レビュー前の候補。
