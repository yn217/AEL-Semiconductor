# EXT-160 AI判断の原文鮮度

## 確認済み

仕様基準 `89f94d3`、実行時 HEAD `b59b12d848f3dd24311157a12404095f47f19634`。Windows、Python 3.10.9。固定入力 J1/S1 の仕様 R1、RTL M1、パタン T1 の版を個別に変更し、無関係な仕様の変更と版欠落を対照にした。

```powershell
python -m unittest discover -s tests/unit -p test_ai_judgment_source_freshness.py
python -m unittest discover -s tests/unit -p test_ai_judgment_freshness.py
```

候補3件、既存4件成功。変更した依存は stale、版不明は unknown、無関係な変更は fresh。再評価案は未送信・未承認で、元判断を保持する。

## 残件

依存参照と版の取得元は呼出側で保証する。実原文の索引接続、Workbench 表示接続、遅延回答の永続化と独立受入は未実施。外部送信や正式レビューの承認は行わない。
