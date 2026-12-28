# #376 Coherency analysis scope

既存の docs/52 §9.2 判定を再利用し、同名 line が異なる instance に存在する場合の誤比較を防ぐ専用候補。snapshot/profile と instance の根拠が欠けるレコードは unknown として保持する。line 判定と litmus 判定は独立する。

基準 HEAD `be28f855`、Python 3.10.9。

```text
python -m unittest discover -s tests/unit -p test_coherency_scoped_analysis_376.py
Ran 3 tests
OK
```

別 instance の同名 line、同一 instance の競合、版/profile 不一致、instance 不明、独立した litmus を確認。候補のため正式 schema/API は変更していない。既存の dirty invariant は規則未定義のまま unknown とする。独立レビューと実ブラウザ検証は未実施。
