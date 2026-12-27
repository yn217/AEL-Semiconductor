# #323 FSM GUI・連携

仕様根拠は docs/41 §5、§6、§9.4 と docs/73。基準は `main@89f94d3`、
作業時 HEAD は `f56b19ab9816b19879066db71ffea3185e0a49bc`。

既存の `viewer/features/contracts/fsm-contract.mjs` は版固定の
`/api/fsm/{snapshot}` を読み、図・表・原文選択を同じ状態・遷移 ID で表示する。
Core の `build_sync_model` / `select` は図、表、RTL case/if、SVA の
明示リンクを双方向に解決し、欠落リンクは unknown とする。

専用 Viewer に `resolveFsmReveal` と `sael:fsm-reveal` の受信を追加した。
明示した anchor または ID から一意に選択を復元する。版/profile 不一致、
曖昧な anchor は拒否する。選択通知に FSM ID、snapshot、profile を含める。
配置変更は意味の digest を変えない。正式 schema/API は変更していない。

Windows、Python 3.10.9、Node v24.18.0。
`node tests/fsm_contract.test.mjs` 成功。
`python -m unittest discover -s tests/unit -p test_fsm_acceptance_324.py -v`
成功。後者は専用の `tests/fsm_navigation_323.test.mjs` も実行する。

制限として共通比較画面から `sael:fsm-reveal` を送る接続は未実装。
既存の原文/RTL/検証へのジャンプは anchor の種類を共通 Viewer 側で照合する。
RTL/SVA の anchor が記録されていない場合は解決できない。
実ブラウザ E2E は今回未実行。双方向の実画面操作とライト/ダーク表示は未確認。
独立レビュー前の候補。
