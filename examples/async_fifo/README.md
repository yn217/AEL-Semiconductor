# 非同期FIFO 評価fixture

`specs/async_fifo.md` を仕様の正本とし、RTL、SVA、二クロックのテストベンチを
比較用に登録した。製品RTLとしてのCDC/RDC signoffは行っていない。

Workbenchには `python sael.py --project examples/async_fifo serve` で接続する。
REQ-AF-001〜007の関連付け、SVA、停止・再開パタンはレビュー前の候補。
構造検査の版付き証跡 `EV-AF-STRUCTURAL-01` を登録済み。
`VP-AF-07` は原文の構造検査結果、`VP-AF-01/02` はシミュレーション未実行のため判定不能。
物理CDCの安全性や動作検証のPASSは示さない。入力版が変わると旧版として扱う。
構造検査は `python -m sael.verification.async_fifo_workbench --project examples/async_fifo` で再実行できる。
シミュレーションの実行記録は
[SVA](../../docs/async-fifo-sva-evidence.md)と[停止・再開](../../docs/async-fifo-clock-stop-evidence.md)を参照。

原文を変更した場合はハッシュと範囲を再確認する。
`create_draft_records.py` は名前付きdraftレコードを上書きするため、
手動レビュー済みの編集を保護した上で意図的に再生成するときだけ実行する。
