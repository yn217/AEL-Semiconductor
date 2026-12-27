# EXT-148 / #265 巨大ordinal境界の採用前確認

基準コード 9e3f66f2。Windows / Python 3.10、Node.js。
固定入力は二値軸80個、総数 1208925819614629174706176。
直積全体を生成せず、2^53+1、末尾、空の検索ページを既存プレビューで取得。
独立した混合基数計算で非フィルタ行・総数・次位置を照合した。
ブラウザ側の既存集計で BigInt の再開位置と未評価表示を確認した。

```powershell
$env:PYTHONPATH='src;.'
python -B -m unittest discover -s tests/unit -p test_ordinal_boundary_probe.py
python -B -m unittest discover -s tests/unit -p test_ordinal_preview_boundary.py
node tests/ordinal_boundary_preview.test.mjs
```

Python 6件、Node 成功。非正規整数、数値型、誤った位置、未評価の誤表示を拒否。
フィルタ後の一致内容、制約充足、永続 cursor の版管理、性能保証は未検証。
候補プローブは読み取り専用。採用段階、型上限、権限は #106 で決定する。
独立レビュー・採否決定は未実施。
