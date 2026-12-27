# #330 Arbitration・Scheduling データ型

- 対象 docs/43 §9.1。確認時 HEAD は `f56b19ab`、Windows / Python 3.10.9。
- 既存の候補 schema と `check_arbitration_contract` を再利用し、選択した Arbiter、Fairness、GrantRecord を読み取り専用の候補束として取得する `build_arbitration_bundle` を追加。
- GrantRecord に arbiterRef がないため、呼出元が関連付けを指定する。同一 instance の別 Arbiter の requester や lockOwner、pointer 範囲を流用しない。未判定と元の承認状態を保持する。
- `python -m unittest discover -s tests/unit -p test_arbitration_bundle.py -v` は 3 件成功。
- `python -m unittest discover -s tests/unit -p test_arbitration_contract_model.py -v` は 21 件成功。
- 正規 schema・API・UI の変更、全体試験、独立レビューは未実施。候補データの妥当性確認であり、調停動作の検証や承認は示さない。
