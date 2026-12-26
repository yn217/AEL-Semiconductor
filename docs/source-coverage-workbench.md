# 原文カバレッジ Workbench

原文側で定義した期待単位と処理証跡を SQLite 台帳に登録すると、Workbench の「原文カバレッジ」で現在の snapshot と profile に一致する範囲を閲覧できます。

対象 JSON は `source_coverage_ledger.validate_scope` が検証する形式を使用してください。分母は原文の inventory・分解結果から用意し、AI の回答件数から生成しないでください。

分解済みの manifest を原文と照合してから、ローカルの識別台帳へ登録できます。
まず `--commit` なしで対応候補の集計を確認します。既存文書の改訂には
`--old-revision` と `--old-manifest-digest` を指定してください。
未解決の対応は承認されるまで識別子を引き継ぎません。

```powershell
python -m source_identity_import --manifest manifest.json --source spec.md --db identity.sqlite3
python -m source_identity_import --manifest manifest.json --source spec.md --db identity.sqlite3 --commit
python -m source_coverage_build --inventory inventory.json --structures manifests --identity-db identity.sqlite3 --scope-id scope-1 --project project-1 --snapshot rev-1 --profile default --output scope.json
```

`--structures` は `manifest-<原文SHA256先頭16桁>.json` の格納先です。
生成直後の処理状態はすべて未処理、分母は暫定です。構造や識別子が不足する単位も残します。

```powershell
python -m source_coverage_store --db .sael/coverage/source.sqlite3 scope.json --actor alice --reason "原文台帳を登録"
```

既存範囲の更新には理由を記録し、競合検出には `--expected-version` を指定できます。画面は読み取り専用です。処理率が 100% でも、意味的網羅性の証明や承認を意味しません。未知の要素数や件数不一致があれば分母を暫定と表示します。
