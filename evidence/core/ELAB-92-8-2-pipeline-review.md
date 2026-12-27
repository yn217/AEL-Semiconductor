# 92章 §8.2 / #295 パイプライン公開前レビュー候補

既存 `elaborated_design.stage_report`、`publishable`、`failed_scopes` を利用する。専用 `elaboration_pipeline_review.py` は各段階の完了根拠を確認し、不明・部分・失敗段階がある場合は公開候補にしない。旧 snapshot を返し、実際の公開は行わない。

固定の top 階層、include 循環、未解決 parameter、展開上限を使用。既存の nominal `elaborated` だけでは全段階の完了を証明できないこと、失敗 scope と旧版保護を確認した。現行 stage report は generate/bind 等を部分対応とするため完全公開の推定はできない。

Windows 10 (10.0.19045)、Python 3.10.9 で以下が成功した。

```powershell
$env:PYTHONPATH='src;tests;.'
python -B -m unittest discover -s tests/unit -p test_elaboration_pipeline_review.py
python -B -m unittest discover -s tests/unit -p test_elaboration_pipeline_gate.py
python -B -m unittest discover -s tests/unit -p test_elaborated_design.py
```

新規 3 件、既存 3 件と 149 件。実パーサの展開、macro span の完全対応、依存抽出、正式公開と独立受入は未確認。既存実装の段階報告と公開条件の整合は製品統合時にレビューする。
