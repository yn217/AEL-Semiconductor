# Memory sequence candidate runner

`python -m sael.core.memory_sequence sequence.json --snapshot S --profile P` は連続サイクルの仕様予測と観測比較を JSONL で出力します。入力の `snapshot` と `profile` は指定値との一致が必要です。

入力は `memory`（既存のメモリ契約モデル）、`initial`（十進アドレス文字列から整数値への疎な表）、`cycles` を含む JSON オブジェクトです。各 cycle は 0 から連続する `cycle` と `accesses` を持ちます。任意の `observations` は既存の比較形式を使います。

予測は仕様から計算し、観測値で状態を補完しません。不明な書き込み後の値は、完全に決定できる書き込みまで不明です。読み出し出力の履歴は自動推定しないため、必要な場合は `previousOutput` を各サイクルに明示します。実行結果は候補解析で、シミュレーション合格や承認を意味しません。

大きな疎メモリでは `--touched-only` を指定できます。各サイクルの出力と比較をアクセス先および観測されたアドレスに限定し、その他の状態は内部に保持します。
