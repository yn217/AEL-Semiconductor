# 原文索引の局所計測

`python -B tools/astra_source_benchmark.py --file path/to/file.sv --samples 200`
で読み取り専用の原文を計測できる。合成データは
`python -B tools/astra_source_benchmark.py --synthetic-lines 1000000 --samples 200`
で一時領域に生成する。必要なディスク容量を確認してから実行する。

索引構築時間、初回・反復アクセスの分位点、原文ハッシュを出力する。独立した逐次読み取りで選択行を照合する。OS キャッシュは制御せず、ブラウザ描画時間は測定対象外となる。原文やファイルパスは出力しない。
