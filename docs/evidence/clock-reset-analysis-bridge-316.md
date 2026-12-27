# 40章 §8.2 クロック・リセット解析橋渡し

## 確認済み

仕様基準 `89f94d3`、実行時 HEAD `ce30cbf596c6cd1aa2fcadf2a04ab4b8257bd9ec`。Windows、Python 3.10.9。固定入力は S/P/func の clock、crossing、reset と版付き RTL 観測。

```powershell
python -m unittest discover -s tests/unit -p test_clock_reset_analysis_bridge.py
python -m unittest discover -s tests/unit -p test_clock_reset_domain.py
```

候補4件、既存解析50件成功。同期段数の不一致、対象クロックの edge 数不足、異 profile の証跡拒否、ICG test enable の不一致を確認した。

## 残件

既存候補型を検証して既存解析へ渡す。周波数範囲から同期関係や単一周波数は推定しない。pulseInterval を pulseMinWidth とみなさない。RTL 事実の抽出、Viewer 接続、実 STA/CDC/RDC の独立確認と独立受入は未実施。安全証明は生成しない。
