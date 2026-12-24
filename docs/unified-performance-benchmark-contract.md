# v0.96 性能評価・高速化統合契約（候補）

Core の `tests/workbench_scale.py` は従来の時間分布に加え、正確性の確認状態を出力する。`operations` 内の `assessment` は未確認の時間集計であり、照合結果は操作別の `*Assessment` に出力する。原文読み取りには別経路の逐次読み取り oracle を接続する。oracle は計測前にOSキャッシュを温める可能性がある。`performance_summary.summarize_trials` は確認済み試行のみを分位値の対象とし、欠測・失敗・timeout・中断・未確認があれば合格を返さない。環境と fixture の比較可能性は呼出側で確認する。ブラウザの描画時間は Core 計測に含まれない。

逆引きは生成プロジェクトの生の trace レコードから要求 ID 集合を構築し、計測結果の件数と先頭ページを照合する。結果は `reverseAssessment` に出力する。範囲照合は生の trace と anchor の半開区間から期待範囲を構築し、`rangeAssessment` に出力する。window は選択要求の読み込みと trace ID 集合、impact は全件数と先頭ページの anchor・trace 対応を照合し、`windowAssessment` と `impactAssessment` に出力する。個別 JSON と bundle を読み取り、表示索引の処理は oracle に使用しない。これらの照合は生成fixtureの直接関連を対象とする。

Workbench の「描画計測」は選択の完了、15秒のタイムアウト、途中の選択変更・候補表示による中断を分けて記録する。RTLの完了には、要求の取得後に表示領域内の強調範囲が描画されたことを要する。2フレーム後のDOMと表示範囲を確認する。成功分の分位値だけでは B02 の合格を判定できない。
03/48/96、rendering-performance-contract、rendering-advanced-optimization-contract、v0.90〜95を補完。48はDUT性能でありAEL製品性能と混同しない。既存P0目標を維持。追加数値は未承認候補、実測なし。

## 1. 性能目標台帳
|ID|操作|条件|p95上限|区分|
|---|---|---|---|---|
|B01|初期操作可能表示|既存索引、local、基準fixture|1500ms|既存P0|
|B02|選択→対向正確highlight|cache済み|150ms|既存P0|
|B03|10k行file open→対象行描画|非cache|500ms|既存P0|
|B04|入力→局所UI反応|warm|100ms|v0.93候補|
|B05|一覧先頭page|warm、100万trace等|300ms|v0.92候補|
|B06|図/波形初期表示|cached、D1/T1|1000ms|v0.39候補|
|B07|操作中frame interval|60Hz|16.7ms、p99 33.4ms|v0.39候補|
|B08|overlay更新|cached|50ms|v0.39候補|
|B09|初期Workbench|B01同条件|800ms|v0.40 stretch|
|B10|図初期表示|cached|200ms|v0.40 stretch|
|B11|階層切替|cached|50ms|v0.40 stretch|
|B12|100信号×500cycle波形|cached|200ms|v0.40 stretch|
|B13|hover/overlay|cached|16.7ms|v0.40 stretch|
B07は60Hzの実refresh周期と比較し、16.7msの丸めを記録。120Hzは別stretch。B04はB02完了と異なる。cold process/初回索引/全量解析/増分/solver/AIには未承認の固定時間を設定しない。測定後予算を決める。

## 2. Fixture規模
|tier|要求|trace|RTL行|用途|
|---|---:|---:|---:|---|
|S|100|500|10000|単体IP候補|
|M|10000|50000|1000000|既存P0基準|
|L|100000|1000000|5000000|拡張候補|
|XL|500000|5000000|10000000|stress候補|
行数だけでなくfile/module/instance、最大file、階層深さ、fanout、anchor密度、重複名、profile数、Unicode、include/macro分布をmanifest固定。均一/偏り/巨大hubを分離。合成と実IPを別集計。L/XLはMVP必須でない。
既存D1=1000 instance/5000 net/20000 segment、D2=10000/50000/200000。T1=100×500、T2=1000×100000、疎/密別。V1=100万候補×20列（論理、全実体化禁止）。work item100万、巨大ordinal、長文/長行、1万行fileを個別負荷にする。fixture seed、generator版、digest、実数、可視数を記録。10M行生成は今回未実施。

## 3. 環境
基準案: Windows10/11またはLinux、8core以上、RAM32GB、SSD、Chromium、1920×1080 DPR1 60Hz。CPU型/物理論理core、RAM、SSD、GPU/driver、OS/browser、電源設定、温度、空き容量、他負荷、build/依存版、起動引数を記録。WindowsとLinuxを混合集計しない。CPU-only/低GPU、125/150%表示、複数paneを追加条件。ユーザー環境を基準の代替とする場合は別ラベル。

## 4. cache条件と計測
C0 初回索引なし、C1 process/browser coldだが既存索引、C2 app warm・対象file/scene cacheなし、C3 対象cache済み、C4 OS page cache cold（実施可能な場合）。OS cache消去不能は明記しcoldと断定しない。B01の既存索引条件とC0を混同しない。各条件30試行、warmup回数と操作列固定。nearest-rank p50=15番、p95=29番（n30）、p99は30番。frameは操作中の全sampleと試行別統計を併記、idle除外。失敗/timeoutは別計数し必須試行の失敗があれば合格不可、成功分のpercentileは参考値。計測開始/終了は単調時計、跨processはtrace correlationで結合し異時計の単純減算禁止。
B01はnavigation→本文/ナビ/選択利用可能、B02はuser event→正しいtoken/contextの対向描画、B03はopen→正しい対象行描画。API応答だけを終了としない。局所UI反応と完了を別marker。browser paint確認はPlaywright trace/描画markerと独立操作oracleを使用。測定instrumentation overheadも比較。

## 5. 処理別計測
起動: process、server ready、bundle、context、first page、viewer ready。
解析: acquire/preprocess/parse/elaborate/normalize/graph/anchor/index/check/publish。
検索: exact ID、symbol、FTS日本語、短文字、span逆引き、trace多対多、filter/sort、次page。
増分: comment、局所式、port、parameter、include、macro、package、profile、仕様/証跡変更。affected count/cache hit/invalidated countと全量比を保存。意味同値が先。
組合せ: 生成速度、first page、frontier、solver timeout、checkpoint比較、cancel latency、再開重複。合法/未定義/未探索を保持。全候補の一括展開禁止。
AI: queue/入力構築/外部応答/検証/重複排除/承認待ちを分離、token、費用、retry、cache hit、既知不足recall、未処理scope。モデル差を混合しない。速度改善のための検出率低下は別評価。
DB: build/query plan/scan rows、DB/WAL/temp、write lock、checkpoint、recovery、GC。work/journal耐久性を落として比較しない。
GUI: long task>50ms、DOM数、JS heap、process RSS、CPU/GPU推定byte、draw call、転送byte、GC、frame、input latency。GPU実測不可はnull。process tree RSSの共有ページ二重計上を注記。

## 6. 高速化優先順位
P0 仮想化、可視範囲、ページング、選択token、索引、増分、foreground優先、不要処理cancel。
P1 retained GPU、instancing、tile/事前compile、SoA、波形pyramid、dirty range、Worker/Transferable、LRU。
P2 binary transport、WASM SIMD、glyph atlas、prefetch、SAB（isolation成立時）、WebGPU任意。
各変更は同一fixture/環境/操作のbaselineとcandidateを交互実行。正確性oracle一致→性能比較→資源/副作用評価。複雑化の効果が測れなければ採用しない。LODで接続/バス幅/短pulse/XZ/異常を消さない。元図layoutDigest固定。予測値を実測扱いしない。

## 7. 資源と長時間運用
描画既存候補CPU/GPU各128MiB/pane、全pane各256MiBを維持、JS heap/Monaco/Core/DBとは別予算。全体上限は実測後。visible pin、LRU、dispose、worker終了、GPU context loss fallback。候補soak: 100回pane開閉、1000回選択、30分連続pan/zoom、8時間混合操作。開始/steady/end/解放後のmemory、handle、worker、WAL、latencyを記録。GC強制有無を分離。増加傾向を評価し、単発heap差だけでリーク断定しない。容量/予算超過はpartial/明示診断、旧snapshot保護。cancel後も結果publish禁止を検査。

## 8. 並列性
1/2/4/8 worker候補、実CPU上限まで比較。speedup=T1/Tn、efficiency=speedup/n。throughputとp95を併記。foreground操作と背景索引/AI/探索の競合を混合負荷で測定。queue上限、backpressure、worker memory、SQLite単一writerを維持。過剰並列でUIを悪化させない。順序・worker数で意味射影が変わらないこと。

## 9. 証跡と契約
BenchmarkProfile={id,fixtureDigest,buildDigest,environment,cacheMode,operationScript,repeatCount,seed,limits,oracleRef}。
Sample={runId,operationId,trial,elapsedMs,stageTimings,correctness,executionState,resourceMetrics,traceRef}。
Summary={profileRef,metricId,sampleCount,successCount,failCount,timeoutCount,p50,p95,p99,max,goalRef,verdict,rawDigest}。
論理型候補。欠測null、未実行not_run、環境不一致not_comparable。正式schema/API未作成。保存候補 benchmarks/profiles、fixtures、scripts、results/{runId}。生traceに秘密/原本全文を不用意に含めない。比較レポートにbaseline/candidate commit、差、比率、分布、正確性、制約を記録。PR小規模、nightly M、release P0全条件、L/XL後続。CI共有runnerは傾向確認、正式性能判定は固定環境。回帰閾値は測定分散確定後承認。

## 10. 受入候補
PERF-U01〜36（未実行）: 01 fixture digest、02 環境固定、03 cold/warm、04 30試行、05 p95 rank、06 timeout、07 B01、08 B02、09 B03、10 UI局所応答、11 API first page、12 exact search、13 日本語FTS、14 span逆引き、15 hub、16 全量解析、17 増分同値、18 macro変更、19 profile変更、20 100万候補遅延、21 巨大ordinal、22 solver budget、23 cancel/restart、24 D1、25 D2、26 T1、27 T2短pulse、28 XZ、29 frame、30 overlay、31 GPU loss、32 100回dispose、33 8h soak、34 並列同値、35 背景競合、36 AI品質維持。
既存AT/SCALE-D/SYS-96を置換しない。MVP必須は既存P0と適用済み受入。追加目標は承認まで参考。未測定を達成としない。

## ブラウザ受入計測の準備

`tests/generate_scale_project.py` に `--benchmark-reviews` を指定すると、
先頭31要求の関連付けに合成レビューを生成する。実設計の承認には使用しない。
この準備では索引を一度読み込み、実際の依存digestを算出する。

```text
python -B tests/generate_scale_project.py .sael-cache/scale-release --bundle-size 500 --benchmark-reviews
python -B tests/scale_workbench_server.py .sael-cache/scale-release --port 8794 --report .sael-cache/scale-release-report.json
```

表示中の内蔵ブラウザで `/release-benchmark` を開く。B03は稼働中のアプリで
30個の異なる未表示ファイルを初めて開く。OSとサーバーのキャッシュは温まり得る。
リリース計測には1920×1080以上の表示領域とDPR 1が必要になる。
計測中に表示領域を縮小した場合、その実行は無効とする。
`?smoke=1` は経路確認専用で、リリース判定には使用できない。

## 11. 残作業
fixture generator/実IP棚卸し、正式計測schema、Playwright/CLI runner、環境選定、baseline測定、資源上限・回帰閾値承認、独立レビュー。既存ファイル変更なし。次回v0.97 実装タスク・依存関係整理。
