# EXT-113 候補比較

#230 は #102 の採否レビュー待ち。MVP 受入には算入しない。
基準は `48ce3707`。契約候補は [v0.50](../transaction-lifecycle-contract.md)。
既存 [#28](https://github.com/yn217/AEL--Semiconductor/issues/28) は M2 の動作組合せを扱う。

テスト専用ビューは既存の lifecycle ledger と interaction markers を利用する。
受付前、受付、保持中の明示イベント、終端、キャンセル、解放を個別に表示する。
instance/channel/identityScope/epoch/acceptOrdinal と origin を分け、
外部 ID の一致だけでは履歴を結合しない。受付番号がない要求は独立したまま保持する。
順序欠落・同順位は順序未確定とし、配列順から状態遷移を推定しない。

固定合成 fixture で正常、キャンセル、ID 再利用、期待と観測の分離、
重複 ID、順序不足、終端なし解放を確認した。RTL の実行証跡は含まない。
Windows、Python 3.10.9 で次を実行した。

```sh
python -B -m unittest discover -s tests/unit -p test_transaction_lifecycle_view_candidate.py
python -B -m unittest discover -s tests/unit -p test_interaction_lifecycle_markers.py
python -B -m unittest discover -s tests/unit -p test_transaction_lifecycle.py
```

候補 3 件、既存 marker 7 件、ledger 12 件が合格。
同 edge の合成、reset/epoch、識別子再利用の順序規則、権限と対象段階は
#102 での判断待ち。製品コードと正本は未変更。独立レビューは未実施。
