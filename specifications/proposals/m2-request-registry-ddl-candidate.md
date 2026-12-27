# M2 共通受付レジストリの DDL 候補（G5 / M2-MODEL-04）
基準: `d81b013bb123c337447ba3e58468ed9dca8921df`。[v0.94 共通受付](../data-model/m2-request-publication-contract.md)で未決だったローカル格納案を追加する。正式 Schema/API/DDL と既存ストレージには適用しない。

- [候補DDL](../../contracts/db/m2-request-registry-candidate.sql) は空の専用 DB 用。派生索引でも探索作業DBでもなく、型特有の格納形式を metadata で識別する。復旧時は manifest の格納形式・DDL hash を照合し、user_version の一致だけから同一形式と推定しない。
- `(project_id, request_id)` は提案・承認・探索操作で共用。同じ project に別 action で同じ ID を予約できない。別 project の同名 ID は別物。effect の照合用 `(project_id, operation_id)` も一意。旧 DB の work_request は下流結果の所在であり新規予約の正本ではない。
- 書込接続は foreign_keys と recursive_triggers を有効化・確認し、通常 INSERT のみを使う。INSERT OR REPLACE を禁止し、一意性衝突時は再読込と認可を経る。固定した actor/action/digest/世代を変更しない。認可、元の操作との照合、状態遷移、resultRef の整合、時刻・lease の妥当性は Core の責務である。
- 更新は事前状態と lease_epoch を条件とする CAS。0行更新は無条件再試行せず競合／旧 worker として再判定。DB trigger は epoch 後退を止めるが、CAS や許可された遷移そのものの実装を代替しない。
- 正本 head と下流 DB の副作用は同一 commit とみなさない。`effect_observed` / `committed` に resultRef を要する。安全に effect を特定できないときは recovery_required を維持し、再適用しない。
- 結果 payload・結果参照を退役しても予約は削除・再利用しない。retired は退役後を表す tombstone であり、保管期間・権限・個人情報の削除ポリシーは正式運用レビューで決める。秘密や結果本文をレジストリに複製しない。

## 確認と次のゲート
2026-12-17 JST、クラウド Linux、SQLite 3.55.0。新規レジストリのインメモリ試験11件、既存の型付き保存試験17件、旧候補のDDL smokeが成功した。確認したのは同一IDの競合、型／revision制約、結果参照と状態の組合せ、旧epochのCAS拒否、退役後の再利用拒否、単一DBでの rollback。製品API、実装の認可、OS 電源断耐性、並列 worker・複数DBの復旧、正式移行は未実施。これらなしにM2-MODEL-04やG5を閉鎖しない。

```sh
python3 tests/contracts/check_m2_request_registry.py
python3 tests/contracts/check_m2_typed_storage.py
python3 tests/contracts/check_combination_storage.py
```
