status: not_run. No independent acceptance evidence is stored; nothing here may be read as a pass.

## 実行記録（REM-051 / 再現手順のみ。統合受入ではない）

対象: `examples/soc_eval/manifest.json`（version 0.1-draft, stage M5-bridge-boundary-only）

| 区分 | 内容 |
|---|---|
| 設計案（仕様） | `specs/bridge-contract.md`（レビュー前ドラフト） |
| 製品 | なし（top RTL `sael_eval_soc`、verif、mutation patch は未作成） |
| 参照実装 | なし |
| 独立受入 | なし（oracle 5件・mutation 6件は `not_implemented`） |

再現コマンド（リポジトリ直下）:

```
python -m unittest discover -s tests -p test_soc_eval_manifest.py
```

結果: 7 tests OK（manifest と artifact digest の整合のみを確認。統合の実装・受入は確認していない）

## 未対応範囲（REM-051 は open のまま）

- 4 IP（async FIFO、AXI arbiter、L2 MSHR、NoC credit）の個別受入が未完了。NoC credit は RTL/SVA/パタン/oracle が open。
- bridge 契約の未決事項: BR-WIDTH、BR-CDC-RESP の符号化、BR-NOC-L2 の写像、BR-L2-WRITE の矛盾、profileRefs（`unspecified`）、clock domain。仕様判断が必要なため未実装。
- 独立 oracle（ORC-AXI-LEDGER、ORC-CDC-QUEUE、ORC-MSHR-TABLE、ORC-NOC-CREDIT-LEDGER、ORC-BRIDGE-ASSUMPTIONS）未実装。
- mutation patch と単独検出の実行（MUT-WIDTH、MUT-RESET-ORDER、MUT-CREDIT-LEAK、MUT-ORDER-VIOLATION、MUT-SPEC-GAP、MUT-STALE-EVIDENCE）未実施。
- SOCFX-D01〜D07 の実行なし。
- ブラウザ確認、独立レビュー、別OS実行、外部EDAツールは未実施。
