# Project release rehearsal

REM-055 の限定的な再現手順です。リポジトリ内の FIFO 仕様、RTL、SVA を一時領域へコピーし、復元後のハッシュを照合します。work、registry、index の候補 DDL から作った空の SQLite DB を移行し、ロールバック後の版を確認します。

```powershell
python tests/contracts/check_project_release_rehearsal.py
```

2026-12-28 の実行では 3 ファイルの復元、3 DB の版 2 への移行と版 1 への復帰を確認しました。独立レビュー未入力のため release は `not_evaluated` です。

移行 SQL は一時 DB 専用のマーカー追加です。実案件の全 DB、実際の本番移行 SQL、電源断耐性、独立受入は未検証です。既存プロジェクトやユーザー DB は変更しません。

オフライン DB の版・整合性・バックアップハッシュの読み取り確認には次を使用できます。外部チェックは JSON の真偽値または null として指定します。終了コードは ready が 0、blocked が 1、入力エラーが 2、未評価が 3 です。

```powershell
python -m sael.project.project_backup --target-version 2 --required-check review work.db registry.db
```
