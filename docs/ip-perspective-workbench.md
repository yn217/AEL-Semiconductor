# IP別抽出観点 Workbench

`.sael/coverage/ip-scopes.json` に人間が確認した IP 帰属を登録します。
原文カバレッジの範囲、snapshot、profile、decompositionDigest が一致する場合に表示します。
帰属未確認や AI 候補から IP 観点を確定することはありません。

```json
{
  "coverageScopeId": "scope-1",
  "snapshotId": "snapshot-1",
  "profileId": "default",
  "decompositionDigest": "<原文台帳の値>",
  "scopes": [{
    "scopeId": "fifo",
    "status": "confirmed",
    "confirmedBy": "reviewer",
    "ipKinds": ["fifo"],
    "profiles": ["sync"],
    "occurrences": ["<原文Occurrence ID>"]
  }]
}
```

Workbench の「IP別観点」で範囲を選び、行から質問と原文位置を確認できます。
複合 IP は `interfaces` に名前と kind を指定します。プロトコル版が不明の場合は指摘として残します。
対象外候補は帰属・対象外の詳細に表示します。

IP別結果は `scopeId`、`occurrenceId`、`packId`、`packRevision`、
`perspectiveId`、`inputDigest` と SEC-005 の判定・根拠項目を持つ JSON 配列で取り込みます。
共通観点は SEC-005 側で取り込みます。帰属・pack・原文範囲が変わると旧結果は現行表示に入りません。

```powershell
python -m ip_perspective_import --scope-db .sael/coverage/source.sqlite3 --identity-db identity.sqlite3 --manifest .sael/coverage/ip-scopes.json --results-db .sael/coverage/ip-perspectives.sqlite3 --scope scope-1 --results results.json
```
