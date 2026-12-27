# EXT-145 CLI 再現性

#263 の限定プレビュー。Windows / Python 3.10.9、基準 HEAD `07e4c94b`。
既存 CLI と診断整列キーを再利用する。固定プロジェクトを一時領域へ複製し、
socket/DNS 通信を拒否・記録する環境で hash seed 1、2 の各2回分を比較する。
診断の順序・ruleId・全内容、engine 版、exit、stdout/stderr digest、
入力不変性を確認する。タイムアウトや JSON 不正は成功としない。

```sh
python -B -m unittest discover -s tests/unit -p test_check_reproducibility_preview.py -v
python -B -m unittest discover -s tests/unit -p test_check_diagnostic_order.py -k test_span_insertion_order_does_not_change_sort_key -v
```

新規1件、既存1件成功。正常と原文変更 fixture の strict check を各2回実行。
変更 fixture は非0 exit と異なる診断を確認。外部 EDA、並列 engine、
全規則の決定性、独立受入は未実施。CLI の終了コード・正式契約は変更しない。
