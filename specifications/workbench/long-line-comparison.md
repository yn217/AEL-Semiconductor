# 長行の関連範囲表示

仕様と比較対象の両ペインで、通常の行プレビューを超える列へ移動した際に、
該当列付近の原文を個別に取得して表示する。取得は現行版のハッシュを指定し、
選択変更後の応答は破棄する。列表示は元の行と関連範囲を変更しない。

範囲プレビューが行単位の制限を超えた場合、先頭行の列範囲に縮小して再取得する。
版競合や通信失敗はそのまま通知し、部分表示を完全な原文として扱わない。

対象試験 `node tests/range_reader.mjs`、`node tests/source_window.mjs`。
Edgeでの日本語・絵文字・CRLFを含む長行ジャンプ、列表示、ペイン交換は
`python -B tests/browser_long_line_unicode.py` で確認できる。

1000行を超える原文には、ファイル全体の行位置スライダーを表示する。
ドラッグ中は行番号を表示し、確定時に該当範囲を取得する。
既存の行番号入力と前後移動も使用できる。
内蔵ブラウザの確認には `python tests/inapp_workbench_server.py --long-source-sandbox --port 0`
で起動したURLに `?layoutChild=1&overviewProbe=1` を付ける。
