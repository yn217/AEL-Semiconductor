# #367 Address-space exploration preview

対象は docs/50 §9.3 と 09、33–35 の候補登録です。既存の address-space explorer、登録、09 対応付け、cursor を利用します。

- 仕様の snapshot、profile、version を照合し、同じ範囲の非 deprecated 09 義務だけを解決します。
- 明示されたリンクのみを使用します。未知、適用外、未探索を区別し、候補を検証済みにしません。
- 33 の行 ID と 34 の登録参照を候補ごとに生成し、35 の cursor を内容と版に結び付けます。

実行（Python 3.10、Windows）

```text
python -m unittest discover -s tests/unit -p test_address_space_exploration_preview.py -v  # 2 passed
python -m unittest discover -s tests/unit -p test_address_space_exploration.py -v          # 14 passed
```

専用の読み取り専用プレビュー関数です。API/UI 接続、承認、検証実行、実データでのレビューは対象外です。テストは合成仕様を使用します。
