# 43章 §9.3 調停入力の探索レビュー

仕様基準 `89f94d3`、実行時 HEAD `f56b19ab9816b19879066db71ffea3185e0a49bc`。Windows、Python 3.10.9。

```powershell
python -m unittest discover -s tests/unit -p test_arbitration_vector_review.py
python -m unittest discover -s tests/unit -p test_arbitration_contract_exploration.py
```

専用3件、既存14件成功。request mask、pointer、lock、ready のページに明示的レビューを適用し、対象外、未探索、根拠不足、版違いを区別した。未探索・版違いを既存の33候補として登録し、09義務の参照を profile で検査した。ページの次位置を保持し、全探索完了や検証合格は主張しない。

接続箇所は `sael.analysis.arbitration_vector_review.review_vector_page`。撤回、reset、stall、最終beat、新要求、lock中error の名前付き候補と34登録は既存実装を使用する。個別時系列の自動生成、永続化、Viewer接続、独立受入は未実施。
