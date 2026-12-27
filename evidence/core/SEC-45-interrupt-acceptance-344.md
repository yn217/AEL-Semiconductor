# #344 割込み・例外処理の受入試験

- 対象 docs/45 §7、§9.5。確認時 HEAD `c4d9310f`、Windows / Python 3.10.9 / Node.js 24.18.0。
- 仮仕様から独立した一周期 oracle と故障注入を隔離 fixture に追加。45-AT-01〜05 と IRQ-D01〜D05 を対象とする。
- 45-AT-04 は実際の viewer 描画関数を小さな DOM で実行し、根拠選択と旧版の選択無効化を確認する。ブラウザでの往復移動は未確認。
- `python -m unittest discover -s tests/acceptance -p test_interrupt_scoped_acceptance.py -v` は 10 件成功。skip / xfail は使用していない。
- 全体試験と独立レビューは未実施。製品 RTL の実行結果や受入承認を示すものではない。
