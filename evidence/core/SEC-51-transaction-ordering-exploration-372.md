# #372 Transaction・Ordering 組合せ探索

基準作業 HEAD `be28f855`。docs/51 §9.3 の既存候補登録と 33〜35、09 の対応付けを専用プレビューで接続しました。

同 ID・異 ID、複数 in-flight、accept×complete、retry×応答、reset×stall、timeout、順序逆転の条件を保持します。未探索と根拠付き対象外を区別し、旧 snapshot/profile の証跡は探索済みにしません。義務は明示されたカテゴリと版が一致する場合だけ対応付けます。候補は未承認・未検証です。

```text
python -m unittest discover -s tests/unit -p test_transaction_ordering_preview.py -v  # 2 passed
python -m unittest discover -s tests/unit -p test_transaction_ordering_exploration.py -v  # 20 passed
```

Windows、Python 3.10。合成入力による対象試験です。API/UI 接続、実行結果の承認、独立レビューは未実施です。
