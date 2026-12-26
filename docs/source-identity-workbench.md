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
