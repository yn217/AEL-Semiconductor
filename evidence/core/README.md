# Core の構文状態取得計測

sv-context-scale.json は `python tests/sv_context_scale.py --report .sael-cache/sv-context-scale.json` の実行結果です。100万行の行コメントと末尾のブロックコメントを含む合成ファイルを使用しました。

索引構築を除き、未照会の Source で末尾の構文状態を取得する時間を各3回測定しました。lineScan はコメント行ブロックの高速経路を無効にした比較です。両経路の結果が通常状態で一致することも確認しています。

行コメントと空行だけのブロックを、通常状態からまとめて読み飛ばします。ブロックコメントや文字列の途中では従来の走査を使います。実 RTL の分布やストレージ条件によって効果は異なります。

sv-context-batched.json は先読みを最大64 stride に拡張した後の同じ計測です。strideSkip は256行単位、blockSkip は一括先読み、lineScan は行コメント省略を無効にした経路です。3回の中央値はそれぞれ745ms、611ms、5878ms でした。先読み範囲にはバイト数の上限を設けています。

## RTL 式を含む計測

sv-context-rtl.json は `python tests/sv_context_scale.py --workload rtl --report .sael-cache/sv-context-rtl.json` の結果です。除算と行末コメントを含む100万行の合成RTLで、従来の走査の中央値は10888ms、一括処理は2273ms でした。文字列、エスケープ、ブロックコメント開始の可能性がある位置では従来の走査に戻ります。先読み範囲は状態変化の頻度に応じて調整します。実IPでの効果は未測定です。
