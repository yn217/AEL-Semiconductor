# 100万候補の遅延列挙ストレス（2026-12-22）

記録: [JSON](million-candidates-2026-12-22.json)（REM-054、issue 198、seed 198）。

対象版: 測定時のコミットとソース指紋は JSON に記録されていなかった。記録 JSON を含めた最初のコミットは `2a42620464346e85ee5e850c9ffe649862526e3d`（測定はこれ以前）。今後の出力には `provenance`（commit、ソースの sha256、再現コマンド）を含む。2026-12-28 に provenance 付きで取り直した記録は [million-candidates-provenance-2026-12-28.json](million-candidates-provenance-2026-12-28.json)（commit `51bf73d5e0c5983bc777eac5e2f9e14cf4586e4a`、未コミット変更なし）。現行コードは各軸 105 区間・総数 1,157,625 を生成し、元記録の 101 区間・1,030,301 とは異なる。元記録の生成コードとの差は未確認。Core/HTTP/ブラウザの各区分を含む。
入力: `examples/sync_fifo` を一時コピーし、各軸 50 境界（101 区間）の整数分割を承認した合成 fixture。1,030,301 組合せ。出力: 50 件ずつのページ列挙の時間・メモリ・整合性。候補は評価・実行・承認しない。

再現（Playwright と psutil が必要）:

```powershell
python -B tests/benchmark_million_candidates.py --channel msedge --report <new-output.json>
```

結果（元記録）: Core p95 40.9 ms、HTTP p95 63.2 ms、tracemalloc ピーク 348,892 B（別パス）、ブラウザ前方 30 ページ p95 178 ms。

未対応・未達:
- 判定目標は未設定。仕様（docs/96）はメモリ上限・索引時間を実測後に予算決定とするため、この記録では `no_goal`。達成は宣言しない。
- ブラウザは序数 0 から前方にしか進めていない。任意位置への移動の実ブラウザ計測は未実施（Core/HTTP のみ）。
- 合成 sync_fifo fixture で、実 SoC ではない。他 OS、8core/32GB の参照環境は未実行。
- 独立受入ではない。
