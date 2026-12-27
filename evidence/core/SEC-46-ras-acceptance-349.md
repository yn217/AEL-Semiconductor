# #349 ECC・Parity・RAS 受入試験

- 対象 docs/46 §7、§9.5。確認時 HEAD `b233fe71`、Windows / Python 3.10.9 / Node.js 24.18.0。
- 既存受入試験の独立した拡張 Hamming(8,4) oracle を使用。16 データ値の 1bit/2bit、3bit の保証外と誤訂正例、scrub 優先不足、注入点不一致を確認する。
- 46-AT-01〜05 と RAS-D01〜D05 に対応する正常・故障対を追加。46-AT-04 は実 viewer 描画関数を DOM 模擬で動かし、原文/RTL/パタンの各 anchor 選択と旧版の無効化を確認する。
- `python -m unittest discover -s tests/acceptance -p test_ras_scoped_acceptance.py -v` は 10 件成功。skip / xfail は使用していない。
- 実ブラウザでの往復操作、全体試験、独立レビューは未実施。DOM 模擬はブラウザ操作の証跡にはならない。製品 RTL の実行結果や受入承認は示さない。
