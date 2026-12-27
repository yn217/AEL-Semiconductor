# 38章 §8.4 数値トレース表示

## 確認済み

仕様基準 `89f94d3`、実行時 HEAD `50d1bc0723cb37ef202b3feb72e7efb30cc4faed`。Windows、Python 3.10.9。固定入力 S/P の stage、operation、128bit 値、仕様期待・参照中間値・RTL 実測の出典を使用した。

```powershell
python -m unittest discover -s tests/unit -p test_datapath_numeric_trace_candidate.py
python -m unittest discover -s tests/unit -p test_datapath_numeric_view.py
node --test tests/datapath_numeric.test.mjs
```

候補3件、既存 view17件、Viewer の Node 試験1件成功。巨大整数の十進文字列保持、異版除外、範囲外・出典不一致の unknown、既存 radix 表示を確認した。

## 残件

候補は版付き trace 入力を既存 view に付加するローカル関数。実測波形・参照モデル出力の取得、版固定 API と Viewer への追加接続、実ブラウザ操作、独立受入は未実施。正式 API/schema は変更していない。
