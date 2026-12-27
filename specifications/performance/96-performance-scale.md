# 96 性能・スケーラビリティ v0.16

### 原文検索の同時走査

同一ファイル版の検索は独立した走査を最大2件に制限する。同じ検索語・開始位置の要求は実行中の結果を共有する。待機中の要求はキャンセル可能で、走査が失敗した場合も枠を解放する。異なるファイルの検索は既存の全体検索枠で並列化する。動作確認は `python -B -m unittest discover -s tests -p test_source_search_slots.py` を使用する。

## 1. 範囲
P1。03/05/18/27/35を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: BenchmarkProfile, Measurement, ResourceBudget。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
既存05の目標を優先。小規模FIFO、中規模IP、大規模SoCのfixtureを版固定し、cold/warm、初期表示、選択同期、索引、検索、メモリを分離計測。

## 4. 処理・異常系
増分索引、ページング、仮想化、遅延列挙、キャンセルを利用。全組合せの一括展開禁止。測定環境、p50/p95、最大値、件数を保存。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-96-01: 100万候補の遅延列挙を追加ストレス候補とし、全件メモリ展開なし。実測前に達成宣言しない。
- SYS-96-02: 異snapshot/profileの混用を拒否。
- SYS-96-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-96-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。

## 8. 詳細実装契約 v0.24（レビュー案）
### 8.1 基準と計測単位
03/05のP0目標を維持: 既存索引・ローカルで操作可能初期表示p95<=1500ms、cache済み選択→対向表示p95<=150ms、非cache 10k行ファイルopen p95<=500ms。基準データは10k要求/50kリンク/100万RTL行。Windows 10/11またはLinux、8core以上、RAM32GB、SSD、Chromiumは05の標準環境案。測定環境を保存し差を明示。初回索引は別計測で現時点の固定時間目標なし。
BenchmarkProfile {id,fixtureDigest,hardware,os,browser,buildDigest,cacheMode,operations,repeatCount,seed}。Measurement {operationId,elapsedMs,peakCoreRssBytes?,peakBrowserMemoryBytes?,transferredBytes?,result,diagnostics}。ResourceBudget {scope,metric,limit?,policy,sourceRequirementRef}。未取得のmemoryはnull。
### 8.2 測定
各条件30回。warm-upの回数とcache消去方法を記録しcold/warm混在禁止。初期表示はnavigation開始から操作可能条件（本文/ナビ/選択操作が利用可）まで。選択はユーザーイベントから正しいtokenの対向highlightが表示された時点まで。openは要求開始から対象行描画まで。失敗・timeout・途中計測を除外して高速に見せない。p95は昇順n件のceil(0.95*n)番目を採用する提案（n=30で29番目）。p50/p95/max、失敗件数、測定生データを保存。
### 8.3 スケールと異常
ファイル/可視範囲取得、仮想表/ツリー、FTS、増分索引、世代cacheを利用。全RTLや組合せ直積をブラウザに一括転送しない。35の遅延列挙・cursorを使い100万候補は追加stress試験とする。メモリ上限・索引時間・DB容量は実測後に予算決定。制限到達はpartial/明示診断、旧snapshot保持。増分索引の内容一致を全再索引と比較してから性能を評価。
既存05/11/19/20の規範を維持。未確定の拡張型は正式契約レビューを経る。
### 8.6 詳細受入（未実行）
- SCALE-D01: 03の3つのP0目標を同一fixtureで30回測定。
- SCALE-D02: cold/warm別集計。
- SCALE-D03: 30件p95は29番目（提案）。
- SCALE-D04: timeoutを成功測定から隠さない。
- SCALE-D05: 100万候補を全件メモリ展開しない。
- SCALE-D06: 増分と全再索引の判定一致。
- SCALE-D07: 未測定は達成未確認。

## v0.40 追加描画高速化
[詳細仕様](../workbench/rendering-advanced-optimization-contract.md)。候補仕様・未実測。

### 全体検索の限定測定

`python tests/benchmark_global_source_search.py --files 16 --kib 512 --samples 5`
で一時 RTL ファイルを生成し、索引作成を含む準備時間と全体検索時間を分けて測定する。
異なる検索語と同じ検索語の再検索を分離する。OS キャッシュは消去しない。
[Windows 10 の測定結果](../../evidence/core/global-source-search-scale.json)は
8 MiB の合成データによる限定測定。MVP の 100 万行・30回の受入測定は別途必要。
### アンカー同期位置の再選択

同一 snapshot の仕様アンカーは先頭から順に索引化し、別ファイルへの再選択時に既読の範囲を再走査しない。最大4096ファイルの先頭アンカーを保持し、上限を超える場合も原文順の先頭を選ぶ。`node tests/anchor_scroll_sync.mjs` で重複、索引上限、同期スクロールを確認する。

1024件以上の仕様アンカーからファイルを探す処理は2048件ずつイベントループへ制御を戻す。索引準備中は同期を待機し、準備完了時にスクロール位置を保持して表示を更新する。上限を超えるファイルの検索も分割する。
