# 非同期FIFO 評価fixture

`specs/async_fifo.md` を仕様の正本とし、RTL、SVA、二クロックのテストベンチを
比較用に登録した。製品RTLとしてのCDC/RDC signoffは行っていない。

Workbenchには `python sael.py --project examples/async_fifo serve` で接続する。
REQ-AF-001〜007の関連付け、SVA、停止・再開パタンはレビュー前の候補。
実行成功を示すEvidenceRunは登録していない。実行記録は
[SVA](../../docs/async-fifo-sva-evidence.md)と[停止・再開](../../docs/async-fifo-clock-stop-evidence.md)を参照。

原文を変更した場合はハッシュと範囲を再確認する。
`create_draft_records.py` は名前付きdraftレコードを上書きするため、
手動レビュー済みの編集を保護した上で意図的に再生成するときだけ実行する。
