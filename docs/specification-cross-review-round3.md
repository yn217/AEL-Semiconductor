# 横断レビュー第3回

## 対象と方法

01 の要求構造、02 §3〜5 の YAML 例、19 §1〜3 の優先順位、`schemas/record.schema.json` を照合しました。02 の YAML 例を読み取り、対応する `anchor`、`trace`、`pattern` 定義で Draft 2020-12 検証を実施しました。

## 指摘

| ID | 対象 | 確認結果 | 対応案 | 状態 |
|---|---|---|---|---|
| XREV3-001 | 02 §3 | アンカー例には `anchorKind`、`snapshot.contentHash`、`snapshot.span` 等が不足。現行 schema の Anchor として不適合 | 19 を優先し、`examples/sync_fifo/.sael/anchors/` の実レコードを参照する | 解釈確定、例の改訂は未承認 |
| XREV3-002 | 02 §4 | `from/to` と `anchors` の文字列形式、埋込 `review` が現行 Trace と不一致 | 19 の端点・アンカー配列形式と独立 Review を使用。例は入力ファイルとして使用しない | 解釈確定、例の改訂は未承認 |
| XREV3-003 | 02 §5 | パタン例の必須項目と各フィールドの型が現行 Pattern と不一致 | 19 と `examples/sync_fifo/.sael/patterns/` を参照。旧例を移行入力に使う場合は個別に対応付ける | 解釈確定、例の改訂は未承認 |

19 §1 は説明例より現行 schema を優先すると明記しています。上記は正本の schema を変更する提案ではありません。節全体のレビュー承認と実装合格は別途必要です。
