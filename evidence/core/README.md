# Core の構文状態取得計測

## P0 規模の Core 比較操作

[計測結果](p0-core-audit.json)は Windows 10、Python 3.10.9、
論理20 CPU で取得した。基点は `2c4bbb7`、seed は42。
1万要求、5万トレース、生成RTL 100万行を使用した。行索引の報告値は
末尾空行を含む1000001行。レコードは256件単位の任意バンドル形式を使用した。
30回の window p95 は3.29ms、範囲取得 p95 は0.23ms、逆引き p95 は0.14ms。
初回ロードは66.35秒、増分は5.77秒、表示索引構築は6.70秒だった。
HTTP、ブラウザ描画、標準の個別JSON形式の読込時間は含まない。
P0のブラウザ受入判定には使用できない。

[タグ分岐後の再計測](p0-core-dispatch.json)は同じ snapshot と条件で初回ロード
57.59秒だった。前回66.35秒との各1回の比較で、実行環境の変動を含む。
Anchor の locator は schema の必須かつ一意な type 定数を確認してから
該当分岐を検証する。失敗時と未知のタグでは全スキーマで診断する。
全スキーマとの比較は `python -B -m unittest discover -s tests -p test_anchor_schema_dispatch.py`。

[JSON解析変更後のP0計測](p0-core-json.json)では、同じ snapshot の初回ロードが
48.30秒だった。各条件1回のため、実行時間の差には環境変動を含む。
JSONは重複キーと非有限数を解析時に拒否し、Unicodeエスケープを含む場合は
従来のUTF-8正規化検査も行う。YAMLの検査は従来どおり。
[解析単体の計測](sidecar-json-parse-scale.json)は先頭40バンドルの
メモリ内解析を比較した。再現には上記生成先を用いて
`python -B tests/sidecar_parse_scale.py .sael-cache/p0-core-audit/.sael/anchors` を実行する。

```powershell
python -B tests/generate_scale_project.py .sael-cache/p0-core-audit --requirements 10000 --rtl-lines 1000000 --bundle-size 256
python -B tests/workbench_scale.py .sael-cache/p0-core-audit --allow-bundles --samples 30 --report .sael-cache/p0-core-audit-result.json
```

## FIFO 現行実装の実行記録

[fifo-verilator-current](fifo-verilator-current/capture.json) は Verilator 5.052 で
隔離した FIFO プロジェクトを実行した際の記録。生成した scoreboard リンクと
SVA アダプターを含む入力に対し、32 checkpoint が current として取り込まれた。
元の `examples/sync_fifo` の証跡や承認状態は変更していない。
14 種の前件ヒットは機能カバレッジ率や形式証明を表さない。

整合性は `python tools/capture_fifo_run.py evidence/core/fifo-verilator-current` で確認できる。
再実行は `python tests/run_fifo_sim.py <新規ディレクトリ> --coverage --make-arg=CXX=g++ --make-arg=AR=ar --make-arg=LINK=g++`、
記録の取得は `python tools/capture_fifo_run.py <実行先> <新規記録先>` を使う。
記録には生成時の入力 digest を保持する。原文・トレース変更後の現行性は再実行または
生成プロジェクトの再評価で確認する。コマンド中の一時パスは実行環境固有。

生成先を Workbench で開くには
`python sael.py --project <実行先> serve` を使う。
実行済みプロジェクトに対するブラウザ確認は
`python tests/browser_fifo_run.py <実行先>` で行う。
REQ-FIFO-002 の実行証跡表示、コマンド記録の一致、ログ原文への移動を確認する。
新しく実行した記録には、各ケースの一意な `CASE_PASS` 行の範囲を保存する。
同じケースの checkpoint はそのケース結果行へ移動する。行自体は個別の
checkpoint 出力ではない。過去の記録には範囲を遡及追加しない。

## DEV-001 Linux 起動スパイク

[Linux 実行記録](technology-spike-linux.json)は WSL2 Linux、Python 3.11.18 で
`python -B tools/technology_spike.py --report <report.json>` を実行した結果。
固定依存版を一時環境に導入し、loopback snapshot、ポート競合拒否、再起動時の
snapshot 一致、SV 解析・位置照合の3試験群を確認した。試験の skip はない。
Windows 記録とは fixture の内容ハッシュが異なるため、両者を同一入力の性能比較には使わない。
ブラウザ操作と Linux ネイティブ配布の検証はこの記録の対象外。

## FIFO の実行証跡

`fifo-sva-coverage.json` と `.dat` は WSL2 Linux、Verilator 5.052 で `python tests/run_fifo_sim.py <新規ディレクトリ> --coverage --make-arg=CXX=g++ --make-arg=AR=ar --make-arg=LINK=g++` を実行した結果です。32 checkpoint を記録し、14種類の前件にすべてヒットしました。RTL SHA-256 は `248e05ad2670443fb0e48d30da38a4015cffd325c79c97aa4eb74bef6a87d7ad`、SVA は `2ded8e62112d59c4a7f66351b93dc3624d4b2c7d96f70bb4b8b5f0ac2e56ddd2` です。JSON の rawSha256 は同ディレクトリの `.dat` に対応します。

前件ヒット数は証明結果や機能カバレッジ率ではありません。メモリ保持の前件は共通条件を1回計数し、各セルの独立したカウンタは測定しません。生成時には Verilator 向けにメモリのサンプリングを変換しています。

`fifo-mutations.json` は `python tests/run_fifo_decisions.py --mutations` による行動検査の結果です。正常版と故障9種を分離して実行し、この計測では SVA を無効にしています。

`fifo-mutations-linux-reproduction.json` は Linux、公式タグから build した Verilator 5.052 で `python tests/run_fifo_decisions.py --mutations --compare evidence/core/fifo-mutations.json --log-dir <出力> --review-packet <出力>` を実行し、上の記録の24行と故障9種を観測行まで差分なしで再現した結果です（2026-12-24、Debian 版 5.020 でも差分なし）。記録の期待値・RTL の SHA-256 は CRLF の作業ツリーで取られているため、照合は `line_endings_only` と表示し、LF にそろえた値も残しています。正常対照と故障対照の観測は `fifo-linux-reproduction/` の `normal-operation-log.json` と `fault-operation-log.json` に分け、SVA 前件の到達回数は `run_fifo_sim.py --coverage` の `fifo-sva-antecedents-linux.log` と `fifo-sva-coverage-linux.json`（`.dat` が raw）に分けています。前件14種の到達回数は既存の記録と同じでした。`fifo-oracle-review-request.json` は固定期待値24行を未査読のまま人へ渡す査読依頼で、承認の記録ではありません。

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

## C25: 隔離配布物から既存fixtureを起動（Issue #153, REM-031）部分確認

基準 `origin/main`（`452eb46` 以降）、Windows 10、Python 3.10、pyslang 11.0.0。作業・キャッシュはすべてFドライブ（TEMP/TMP/PIP_CACHE_DIR を指定）。

1. `python -m pip download -r requirements.txt -d <wheelhouse> --only-binary=:all:` で固定版9個（jsonschema 4.26.0、PyYAML 6.0.3、pyslang 11.0.0、pypdf 6.9.2 と推移依存 attrs 26.1.0、jsonschema-specifications 2025.9.1、referencing 0.37.0、rpds-py 0.30.0、typing_extensions 4.16.0）を取得。
2. `python release_bundle.py build <wheelhouse> <bundle>` → OK、`python release_bundle.py verify <bundle>` → OK（manifest検査）。
3. 新しい venv に wheelhouse のみ（`--no-index`）で依存を導入。
4. バンドル内で `python sael.py --project examples/sync_fifo serve --port 18997 --no-open` を起動。`/api/status` は索引完了（`indexState: completed`）、`/` は HTTP 200。同じバンドルから `sael.py --project examples/sync_fifo check` が実行でき、警告20件で終了（リポジトリ版と同じ構成）。
5. 起動後のバンドル内 `examples/sync_fifo` 238ファイルを、リポジトリ原本とSHA-256比較: 変更0・欠落0・追加0。

6. 「新規」: バンドル内の `python sael.py init --root <新規dir>` で作成したプロジェクトを同じ隔離 venv で `serve`（`/api/status` 応答・`/` HTTP 200）、`check` は blocking 1件（TRC-001 `Missing verified_by REQ-GATE-001`）と警告1件（`Only candidates for implemented_by`）を表示。検証リンクが無い新規プロジェクトでは未リンクが期待どおり blocking として出ることを確認（成功扱いにはしていません）。

未実施: Linux、Edge/Chrome での画面確認、配布物の別PCでの導入、独立受入。REM-031/C25 は未受入のままです。
## ローカル起動の技術スパイク（C01 / #129）

`technology-spike-windows.json` は `python -B tools/technology_spike.py --report evidence/core/technology-spike-windows.json` をWindows 10・Python 3.10.9で実行した結果です。sync FIFO fixtureの隔離コピーに対し、loopback snapshot（HTTP 200・64桁digest）、占有ポートの2重起動拒否（終了コード非0・OSError）、停止後の再起動でsnapshotが一致することを確認し、`test_sv_adapter.py`・`test_sv_unit_stream.py`・`test_source_range.py`も実行して全件PASSでした。プロジェクトパスや秘密情報は含みません。Linux側はこの計測では未実施です。
