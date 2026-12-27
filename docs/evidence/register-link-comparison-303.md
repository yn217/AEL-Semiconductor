# 37章 §8.4 レジスタ比較

## 確認済み

仕様基準 `89f94d3`、実行時 HEAD `a2c8602ffa2be7d193ee2aec72e6789264abc28e`。Windows、Python 3.10.9。固定入力は S/P、8bit register、RTL 一致、RAL 幅不一致、FW field 一致、spec 未取得。

```powershell
python -m unittest discover -s tests/unit -p test_register_link_comparison_candidate.py
python -m unittest discover -s tests/unit -p test_register_map_view.py
```

候補3件、既存 view 15件成功。版・profile 不一致、欠落属性は unknown。mirror の値は actual に転記しない。

## 残件

既存 Core view 上の明示属性を比較するローカル候補。実 RTL/RAL/FW/原文からの属性抽出、版固定 API と Viewer への接続、実ブラウザ操作、独立受入は未実施。既存 GUI と正式 API/schema は変更していない。
