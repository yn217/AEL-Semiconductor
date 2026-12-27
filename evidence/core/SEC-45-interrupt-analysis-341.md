# #341 割込み・例外処理の解析規則

- 対象 docs/45 §9.2。確認時 HEAD `c4d9310f`、Windows / Python 3.10.9。
- #340 候補型の mask/polarity/再通知の語彙を既存 Core 規則へ変換する専用 adapter を追加。観測は既存 trace_view、CSR/CDC は既存 check_source に委譲する。
- 追加規則は snapshot/profile と原文 anchor がある明示入力のみ採用する。未対応 pending 規則や旧版の規則は推測しない。
- `python -m unittest discover -s tests/unit -p test_interrupt_analysis_adapter.py -v` は 2 件成功。
- `python -m unittest discover -s tests/unit -p test_interrupt_contract.py -v` は 14 件成功。
- 既存の旧 API は変更していない。製品 API/UI 接続、全体試験、独立レビューは未実施。
