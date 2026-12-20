# Monaco 位置情報スパイク

製品の実行依存には含めない DEV-001 用の比較です。パッケージは npm lockfile で固定します。

```sh
cd tools/spikes/monaco
npm ci --ignore-scripts --no-audit --no-fund
python -B check.py --channel msedge
python -B check.py --channel msedge --render --report render-report.json
```

Linux では Playwright の Chromium を準備して `--channel` を省略できます。Python 環境に Playwright が必要です。JSON を保存する場合は `--report <path>` を指定します。

ローカル HTTP で Monaco を配信し、CRLF、日本語、絵文字、範囲と offset、読み取り専用エディタと装飾を確認します。現行 UI のコードポイント変換との一致も検査します。既定では 10,000 行のモデル生成時間を記録します。外部リクエストは拒否します。

`--render` は SystemVerilog モデルの生成、エディタ作成から二回の animation frame、末尾移動から二回の frame を 10,000 行と 100,000 行で各 3 回測定します。文字列生成は計測外です。出力 JSON は環境ごとの参考値として扱います。
