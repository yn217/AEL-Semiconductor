# C24 / #151 — 承認済み Follow と明示候補クリックの計測

Windows / Edge、1920×1080。合成 fixture は要求10,000件、trace 50,000件、RTL 1,000,000行。
両レポートの snapshot、基準コミット、ソース指紋、実行環境は各 JSON に記録した。
計測時の未コミット差分は計測スクリプト。承認済み Follow と候補クリックは別の測定。

- [承認済み Follow](scale-c151-approved.json) は先頭の承認済み要求30件の初回と再選択を測定。描画は DOM 更新後の2フレームを目安とする。
- `scaleWindowProbe` は別の30要求の compact window を初回と再取得で測定。`coreMs` はサーバーの window 構築時間、`httpTotalMs` は Python クライアントによる応答受信までの時間。`wireCacheHit` の場合は構築を省略している。
- [候補クリック](scale-c151-candidate.json) は明示操作の30回。Follow の値には加算しない。
- ブラウザ側の HTTP 待ち・転送・描画の内訳は `approvedFollowBreakdown` を参照。未観測の Core 時間は null として記録する。

再現には生成済みの承認記録付き bundle を用いる。

```powershell
python -B tests/generate_scale_project.py .sael-cache/scale-p0-reviewed --requirements 10000 --rtl-lines 1000000 --bundle-size 500 --benchmark-reviews
python -B tests/browser_scale.py .sael-cache/scale-p0-reviewed --allow-bundles --auto-follow --warm-selection --core-probe --channel msedge --samples 30 --report approved.json
python -B tests/browser_scale.py .sael-cache/scale-p0-reviewed --allow-bundles --selection-only --channel msedge --samples 30 --report candidate.json
```

この測定は性能の独立受入や実設計データでの性能を証明しない。

## クリーンなコミットでの再測定

[ae27a2ee の30回測定](scale-c151-clean-ae27a2ee-30.json) は Windows 10 / Edge 159、1920×1080、独立した detached worktree で実行した。左右の要求・表示範囲を DOM oracle で30/30確認。HTTP エラーなし。

| 区分 | 初回 p95 | 再利用 p95 |
|---|---:|---:|
| HTTP 待ち | 20.9 ms | 6.9 ms |
| HTTP 転送 | 5.9 ms | 1.9 ms |
| 描画等 | 536.5 ms | 616.3 ms |

再利用の両ペイン p95 は 627.2 ms で、150 ms の目標を超過した。Core 単独の構築・キャッシュ再利用は JSON の scaleWindowProbe に記録。ブラウザで直接観測できなかった Core 時間は未計測のままとした。独立受入は未実施。

実行コマンドは上記の approved コマンドに `--selection-only` を加えたもの。スクロールと候補クリックは今回の測定対象外。

## 前後状態キャッシュの拡張後

[7f81207f の測定](scale-c151-context-cache-30.json) は同じ規模の合成データ、Windows 10 / Edge 159 で実行。RTL 前後状態の保持件数を16から256へ変更し、版ハッシュで分離した。再利用の両ペイン p50 は72.9ms、p95 は135.6ms。DOM oracle は初回・再利用とも30/30。計測時のソース指紋は JSON に記録した。

前後状態の取得と構文解析の工程時間、sv-context の通信待ちとサーバー処理時間も記録した。前後状態のキャッシュヒット時には通信が発生しない。150ms との比較はこの環境での再利用測定であり、独立受入や全作業負荷の達成を保証しない。
