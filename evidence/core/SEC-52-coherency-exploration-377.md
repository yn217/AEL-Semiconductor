# #377 Cache Coherency・Memory Ordering 組合せ探索

基準作業 HEAD `be28f855`。docs/52 §9.3 の既存探索と登録を専用プレビューで 33〜35、09 に接続しました。

同 line・別 line、read/write/evict/refill/snoop、dirty/clean、transient、競合 owner、barrier、agent reset を列挙します。仕様の期待と対象外には根拠を要求します。現行 snapshot/profile の 09 義務のみを明示ルールで対応付け、対象外と未探索を区別します。結果は未承認・未検証の候補です。

```text
python -m unittest discover -s tests/unit -p test_coherency_exploration_preview.py -v  # 2 passed
python -m unittest discover -s tests/unit -p test_coherency_contract_exploration.py -v  # 17 passed
```

Windows、Python 3.10。合成入力による対象試験です。API/UI 接続、製品実行、独立レビューは未実施です。
