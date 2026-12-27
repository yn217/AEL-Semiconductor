# #371 Transaction ordering view

docs/51 §9.2 の Core 判定を既存ビュー形式へ投影する候補。入力の順序、ID、規則の根拠を保持し、未記述の例外や同時測定点を unknown とする。RTL の動作検証は行わない。

対象テスト

```text
python -m unittest discover -s tests/unit -p test_transaction_ordering_view_bridge.py
Ran 4 tests
OK
```

Python 3.10.9。異 ID の合法な逆順、根拠の伝達、未記述の例外と retry、同時測定と reset、入力異常を確認。API の接続は共有ファイル側で必要。接続先は transaction-ordering/view の `analyze` 呼出しで、`analyze_ordering_view` を使用する。観測完了は明示された場合のみ指定する。
