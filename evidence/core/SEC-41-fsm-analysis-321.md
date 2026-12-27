# #321 FSM 解析規則

- 対象 docs/41 §9.2。確認時 HEAD は `f56b19ab`、Windows / Python 3.10.9。
- 既存の `fsm_contract.analyze_fsm` と候補型検査を利用する読み取り専用の接続を追加。
- `preview_fsm` は指定 snapshot/profile を照合し、明示された guard の値の積と信号領域を §91 の有限領域ソルバーへ渡す。pre 状態別の guard payload と診断を返す。状態・出力・資源の期待を個別に保持する。
- 入力例の guard と信号領域は仕様側の明示入力が必要。未対応の領域、未記述の guard、根拠のない優先順位は確定しない。33 の候補登録や製品 API への接続、正式 schema の変更は行っていない。
- `python -m unittest discover -s tests/unit -p test_fsm_analysis_preview.py -v` は 2 件成功。
- `python -m unittest discover -s tests/unit -p test_fsm_contract.py -v` は 17 件成功。
- 全体試験と独立レビューは未実施。検証実行・承認・実装の受入を示す証跡ではない。
