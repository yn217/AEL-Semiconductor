# M2 作業DBの確定記録・再送候補（CR99-06）
基準 `5dea2635fad709dc30200d460aec863e55a7559d`。[横断静的監査 §4](../analysis-engine/cross-contract-static-audit.md) の停止点を、探索作業DBに限定して実行可能な対照へ落とす。正式契約や既存データ移行ではない。

## 保存と再開
1. 共通受付が確保した project/request/operation、actor、action、digest と lease を Core が照合。探索作業DBを `BEGIN IMMEDIATE` で開始し、同一 operation の結果がすでにあるかを先に調べる。参照不能なら未適用と仮定しない。
2. 未適用が確認できた新規操作だけ、現行 run/revision に対して CAS を行う。run の更新、work_request の結果、[receipt](../../contracts/db/m2-work-effect-receipt-candidate.sql) は**同じ作業DBトランザクション**で確定。いずれか失敗なら全体を rollback。共通受付の DB とこの DB は別 commit。
3. 確定済み receipt の project/request/inputDigest/run は対応する work_request と外部キーで一致させる。一致する記録があり、現在の認可も得られる再送は既存結果を再利用する。異 digest / action、旧 lease による新規適用、壊れた参照、異なる record は自動再適用せず、競合または要復旧とする。
4. このDDLは空の作業DBに `combination-work-scope-candidate.sql` を適用した後で使用する。旧 work_request に receipt を後付けする移行は未定義。別DBにある予約の実行単位や認可・権限との一致、旧workerの拒否、revision の単調性は Core が検査する。SQLの参照制約だけで再送制御全体を保証しない。

## Linuxで確認した範囲
`python3 tests/contracts/check_m2_work_effect_receipt.py`：SQLite 3.55.0、一時ファイルの作業DB、3件成功。
- commit 前に子プロセスを停止すると更新・レスポンス記録・receipt は全て未確定。再試行を1回だけ適用。
- commit 後・応答前に停止すると、再起動後も更新・receipt は残り、対照の再送で cursor は二重加算されない。
- 未対応 digest と同一 request の別 operation は拒否。正しい別 request の記録は許容。

製品API、共通受付DBとの往復、同時worker、実電源断、Windows、正式移行は未検証。今回のテストは作業DBの限定対照であり、CR99-06 / G5 は未閉鎖。
