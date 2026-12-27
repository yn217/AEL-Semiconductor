# #354 電力ドメイン・低消費電力の受入試験

- 対象 docs/47 §7、§9.5。確認時 HEAD `b233fe71`、Windows / Python 3.10.9 / Node.js 24.18.0。
- 隔離した仮仕様で isolation→off、restore→accept の期待を明示し、製品 Core の analyze が抽出した制約を順序検査へ渡す。欠落・逆順・循環を確認する。
- 47-AT-01〜05、PWR-D01〜D05 を対象に、保持対象の競合、in-flight 未定義と指定値、旧 UPF の失効を確認する。
- 47-AT-04 は実 viewer 描画関数を DOM 模擬で実行し、原文・RTL・検証パタンの選択 callback を確認した。
- `python -m unittest discover -s tests/acceptance -p test_power_scoped_acceptance.py -v` は 10 件成功。skip / xfail は使用していない。
- 実ブラウザでの往復移動、全体試験、独立レビューは未実施。仮仕様の試験結果であり製品動作や受入承認は示さない。
