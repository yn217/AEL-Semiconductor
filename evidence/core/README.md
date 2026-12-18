# Core の構文状態取得計測

## FIFO の実行証跡

`fifo-sva-coverage.json` と `.dat` は WSL2 Linux、Verilator 5.052 で `python tests/run_fifo_sim.py <新規ディレクトリ> --coverage --make-arg=CXX=g++ --make-arg=AR=ar --make-arg=LINK=g++` を実行した結果です。32 checkpoint を記録し、14種類の前件にすべてヒットしました。RTL SHA-256 は `248e05ad2670443fb0e48d30da38a4015cffd325c79c97aa4eb74bef6a87d7ad`、SVA は `2ded8e62112d59c4a7f66351b93dc3624d4b2c7d96f70bb4b8b5f0ac2e56ddd2` です。JSON の rawSha256 は同ディレクトリの `.dat` に対応します。

前件ヒット数は証明結果や機能カバレッジ率ではありません。メモリ保持の前件は共通条件を1回計数し、各セルの独立したカウンタは測定しません。生成時には Verilator 向けにメモリのサンプリングを変換しています。

`fifo-mutations.json` は `python tests/run_fifo_decisions.py --mutations` による行動検査の結果です。正常版と故障9種を分離して実行し、この計測では SVA を無効にしています。

`fifo-mutations-linux-reproduction.json` は Linux、Debian 版 Verilator 5.020 で `python tests/run_fifo_decisions.py --mutations --compare evidence/core/fifo-mutations.json` を実行し、上の記録の24行と故障9種を観測行まで差分なしで再現した結果です。故障対照の観測は `fifo-fault-controls-linux.log`、SVA 前件の到達回数は `run_fifo_sim.py --coverage` の `fifo-sva-antecedents-linux.log` と `fifo-sva-coverage-linux.json`（`.dat` が raw）に分けています。前件の到達回数は 5.052 の記録と同じでした。`fifo-oracle-review-request.json` は固定期待値24行を未査読のまま人へ渡す査読依頼で、承認の記録ではありません。

sv-context-scale.json は `python tests/sv_context_scale.py --report .sael-cache/sv-context-scale.json` の実行結果です。100万行の行コメントと末尾のブロックコメントを含む合成ファイルを使用しました。

索引構築を除き、未照会の Source で末尾の構文状態を取得する時間を各3回測定しました。lineScan はコメント行ブロックの高速経路を無効にした比較です。両経路の結果が通常状態で一致することも確認しています。

行コメントと空行だけのブロックを、通常状態からまとめて読み飛ばします。ブロックコメントや文字列の途中では従来の走査を使います。実 RTL の分布やストレージ条件によって効果は異なります。

sv-context-batched.json は先読みを最大64 stride に拡張した後の同じ計測です。strideSkip は256行単位、blockSkip は一括先読み、lineScan は行コメント省略を無効にした経路です。3回の中央値はそれぞれ745ms、611ms、5878ms でした。先読み範囲にはバイト数の上限を設けています。

## RTL 式を含む計測

sv-context-rtl.json は `python tests/sv_context_scale.py --workload rtl --report .sael-cache/sv-context-rtl.json` の結果です。除算と行末コメントを含む100万行の合成RTLで、従来の走査の中央値は10888ms、一括処理は2273ms でした。文字列、エスケープ、ブロックコメント開始の可能性がある位置では従来の走査に戻ります。先読み範囲は状態変化の頻度に応じて調整します。実IPでの効果は未測定です。

## UTF-8 検索

`utf8-search-scale.json` は `python tests/utf8_search_scale.py --report .sael-cache/utf8-search-scale.json` の結果です。日本語コメント100万行と末尾の一致を含む合成ファイルを使用しました。索引構築を除く検索時間の3回の中央値は、テキスト走査4125ms、一括検索777ms でした。両経路の一致位置も照合しています。実IPでの効果は未測定です。

一括検索は最大4MiBずつ処理します。遠い一致候補ではプレビュー用の前文を残して読み飛ばします。近い一致候補、単独CRなどは従来のテキスト走査に戻し、UTF-8文字とCRLFの境界を保持します。

## 関連線の文字位置変換

`node tests/trace_geometry_scale.mjs <出力JSON>` は文字位置変換だけのCPU計測です。`trace-geometry-scale.json` の5回の中央値は従来251ms、変更後106ms でした。BMP文字ではUTF-16位置を直接使用し、補助平面の文字を含む場合はコードポイント単位の走査を維持します。DOMレイアウト時間は含みません。

## RTL 色分けの Worker 転送

`node tests/sv_lex_wire_scale.mjs <出力JSON>` で密な192行の構文解析と転送を計測します。`sv-lex-wire-scale.json` の5回の中央値はオブジェクト転送323ms、型付き配列の転送84ms でした。DOM描画は含みません。ブラウザでは転送配列を直接参照して色分けし、Worker非対応時は従来経路を使用します。
