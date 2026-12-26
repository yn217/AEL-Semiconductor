# 原文版間対応 Workbench

「変更レビュー」から「原文版間対応」を開きます。台帳はプロジェクト内の
`.sael/coverage/identity.sqlite3` を使用します。原文と構造 manifest を準備し、
`source_identity_import` で登録してください。

```powershell
New-Item -ItemType Directory -Force .sael/coverage | Out-Null
python -m source_identity_import --manifest a.json --source specs/a.md --db .sael/coverage/identity.sqlite3 --commit
python -m source_identity_import --manifest b.json --source specs/b.md --db .sael/coverage/identity.sqlite3 --old-revision REV-A --old-manifest-digest <digest> --commit
```

`<digest>` は旧版の Source ID manifest digest です。`--commit` を省くと候補集計を確認できます。
文書、旧版、新版を選び、対応種別と表示側で絞り込みます。行を選択すると原文と根拠を比較できます。
レビュー時は原本のプロジェクト相対パス、確認者、理由を入力します。保存時に原本 hash と台帳状態を再確認します。
分割・統合は組全体を確認し、新しい Source ID を割り当てます。

過去の台帳に記録されていない削除先版は推定しません。対応を確定しても検証 PASS は継承しません。
ブラウザ回帰試験は `SAEL_BROWSER_TEST=1` と Playwright の Edge を使用する
`tests/test_source_identity_browser.py` で実行できます。

## 既存 Anchor の接続

登録済み Markdown 版と同一の原本を参照する AEL range Anchor を接続できます。
まずプレビューで `READY`、`UNVERIFIED`、`AMBIGUOUS` 等を確認します。

```powershell
python -m source_anchor_bridge --project examples/sync_fifo --manifest a.json --source examples/sync_fifo/specs/fifo.md --db .sael/coverage/identity.sqlite3
# 確認後、同じ引数に --commit を追加
```

接続は原文や Anchor を変更せず、台帳に範囲とハッシュを保存します。
対象版の範囲は `--resolve-anchor ANC-SPEC-002` で確認できます。
複数の起点がある場合は `--origin-revision REV-ID MANIFEST-DIGEST` を指定します。
構造要素の原文が変わった場合や PDF/DOCX などの座標変換が必要な場合は、
範囲を推定せず再レビューが必要です。
