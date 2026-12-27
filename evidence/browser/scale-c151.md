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
