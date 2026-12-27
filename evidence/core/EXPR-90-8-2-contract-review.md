# 90章 §8.2 / #280 AST・評価データ契約候補

基準 HEAD `894d41de930ff5f3f8246102685bc97dbf7eceae`。既存 `expression_model.py` の AST・context・result 検査を再利用し、専用 `expression_contract_review.py` で snapshot/profile と入力 digest の一致を確認する。式の解析・評価・承認は実行しない。

固定入力 `s1/p1`、4-state Bits `10xz` の value と、未取得を表す unknown を区別。重複 binding、版差、digest 差、不正演算子・桁を検査した。既存 `eval_result()` は X/Z を unknown に変換するため、§8.2 の区別との不整合が残る。評価側の変更は本候補に含めていない。

Windows 10 (10.0.19045)、Python 3.10.9 で以下が成功した。

```powershell
$env:PYTHONPATH='src;tests;.'
python -B -m unittest discover -s tests/unit -p test_expression_contract_review.py
python -B -m unittest discover -s tests/unit -p test_expression_engine_model.py
```

新規 3 件、既存 28 件。型・データ契約の候補検査まで確認。評価変換の不整合解消、正式 schema 統合、独立レビューは未完了。
