# 原文カバレッジ Workbench

原文側で定義した期待単位と処理証跡を SQLite 台帳に登録すると、Workbench の「原文カバレッジ」で現在の snapshot と profile に一致する範囲を閲覧できます。

対象 JSON は `source_coverage_ledger.validate_scope` が検証する形式を使用してください。分母は原文の inventory・分解結果から用意し、AI の回答件数から生成しないでください。

```powershell
python -m source_coverage_store --db .sael/coverage/source.sqlite3 scope.json --actor alice --reason "原文台帳を登録"
```

既存範囲の更新には理由を記録し、競合検出には `--expected-version` を指定できます。画面は読み取り専用です。処理率が 100% でも、意味的網羅性の証明や承認を意味しません。未知の要素数や件数不一致があれば分母を暫定と表示します。
