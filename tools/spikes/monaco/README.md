# Monaco 位置情報スパイク

製品の実行依存には含めない DEV-001 用の比較です。パッケージは npm lockfile で固定します。

```sh
cd tools/spikes/monaco
npm ci --ignore-scripts --no-audit --no-fund
python -B check.py --channel msedge
python -B check.py --channel msedge --render --report render-report.json
python -B compare_viewer.py --channel msedge --lines 10000 100000 --samples 3
python -B check.py --channel msedge --heap
python -B compare_viewer.py --channel msedge --lines 10000 100000 --samples 1 --heap
```

Linux では Playwright の Chromium を準備して `--channel` を省略できます。Python 環境に Playwright が必要です。JSON を保存する場合は `--report <path>` を指定します。

ローカル HTTP で Monaco を配信し、CRLF、日本語、絵文字、範囲と offset、読み取り専用エディタと装飾を確認します。現行 UI のコードポイント変換との一致も検査します。既定では 10,000 行のモデル生成時間を記録します。外部リクエストは拒否します。

`--render` は SystemVerilog モデルの生成、エディタ作成から二回の animation frame、末尾移動から二回の frame を 10,000 行と 100,000 行で各 3 回測定します。文字列生成は計測外です。出力 JSON は環境ごとの参考値として扱います。

`compare_viewer.py` は一時 FIFO コピーの RTL に同じ生成文を追加し、実際のビューアで先頭生成行と末尾へ移動します。対象行が 3 frame 連続で表示領域に入るまでを測定します。初期ページ読込と索引構築は計測外です。既存アンカーは意図的に旧版のままで、原文閲覧経路を測ります。

`--heap` は Chromium CDP で GC 後のページの JavaScript ヒープを記録します。DOM 関連ヒープと backing storage は別項目です。ブラウザ全体、worker、Core のメモリは含みません。
