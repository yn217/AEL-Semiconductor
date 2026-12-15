# 17 回路図・タイミングチャート・差分レビュー統合仕様 v0.3

M4: 回路図/タイミング連携。M3: 変更影響・左右差分。既存ツールのデータ形式は未調査のため、以下をSAEL側のアダプター契約案とする。既存リポジトリを勝手に変更しない。

## 1. 原則
仕様、RTL、検証パタンだけでなく、設計者が既に作成したブロック図、動作説明図、タイミングチャート、検証波形を同じWorkbenchで閲覧する。既存成果物を正本として維持。トレースの選択によって回路を再配置/再描画しない。図面が未登録なら未登録と表示。AIで生成した図をRTLから抽出した事実と混同しない。

## 2. 回路図アダプター
Artifact metadata: diagramId, schemaVersion, sourceRevision, profileId, rendererVersion, availableViews。
Element metadata: elementId, kind(module/instance/port/net/junction/annotation), parentId, definitionRef?, instanceRef?, connectedEndpoints?, bbox?, label?, width?。
対応リンクのtargetはdiagramId+viewId+elementId+revision。SVG DOMの連番や見かけのラベルだけに依存しない。編集後ID維持、要素削除はmissing、階層移動は候補再解決。
選択API: revealElements(ids, viewportPolicy), selectElements(ids), getSelection(), getElementMetadata(ids), getCapabilities()。描画形式は既存レンダラーの埋込または読み取り専用静的SVG+element mapping。静的画像のみの場合は矩形アンカー精度と表示制限を明示。連携プロトコルは契約試験後決定。

## 3. 回路図の比較ビュー
左=仕様/RTL/検証パタン、右=元回路図。元図は固定、該当するmodule/port/netの色や輪郭を強調。非関連要素は必要に応じて薄く表示し元配置は不変。バス幅、端子向き、階層情報を保持。配線や矢印を追加してフローチャート化しない。
選択時は該当要素が視界内ならズームを維持、画面外なら必要最小限の移動。複数階層にまたがる場合は階層別件数と関連要素一覧。パンくず、親/子階層、戻る/進む、zoom fit。元図を表示するモードと選択強調モードを切替。選択したnetから関連RTL宣言/接続/ドライバと仕様へ移動。
同じmodule定義を4instanceで用いる場合、定義リンクとinstanceリンクを別表示。instanceに特有のparameter/信号幅を混同しない。

## 4. タイミングチャート・波形アダプター
Artifact metadata: timingId, sourceRevision, profileId, provenance(specification/illustrative/simulation/formal), timeUnit, clockDomains, signals, events。
Signal: signalId, displayName, hierarchicalPath?, width, domainId, valueEncoding。
Event/Range: eventId, signalIds, start/end, unit, clockDomain?, phase?。サイクル区間はclock domainと結合し、波形時刻と仕様サイクルを根拠なしに同一視しない。4-state、バス、未知/未観測、圧縮範囲を表示。waveform実測のファイルhash/run IDを保持。
選択API: revealRange(signalIds, interval), selectRange, getSelection, getCapabilities。100信号×500cycleを初期契約fixture候補、長時間の実波形は窓単位で取得。VCD/FST/商用波形への対応は別アダプター検証とする。

## 5. タイミングの比較ビュー
左=仕様の動作条件または検証パタンの期待、右=既存タイミングチャート。該当信号と区間だけを強調し、時刻カーソルとサイクル番号を表示。信号名を選ぶとRTL宣言・ドライバ・仕様へ逆引き。仕様の期待タイミングと実測波形を色とヘッダで区別。
右に同じ時刻基準を持つ複数波形を表示する場合のみカーソル同期。別domainや別runの波形は手動アンカーによる時点対応。動作説明用の値を検証PASSに使用しない。期待と実測が異なる場合は条件、観測時点、版、runを示して比較。自動判定は正式checker結果のある場合に限定。

## 6. 差分レビュー
画面モード:
- Spec old × Spec new: 章/段落/表セル単位の追加・削除・変更。要求IDを維持して移動を区別。
- RTL old × RTL new: side-by-side diff。行差分と構文差分を区別。条件式、幅、reset、priorityの変更候補を表示。
- Pattern old × Pattern new: 前提/刺激/期待/checkpoint/観点のfield単位差分。
- Diagram old × Diagram new: 同一element IDで構造・接続・配置差分を区別（後続）。
上下同期は同一成果物の差分対応行が存在するときだけ既定ON、通常の仕様×RTL比較は独立スクロール。双方のrevision/profile、dirty状態、比較対象を常時表示。変更箇所を選択すると下部ドロワーに関連要求・実装・パタン・証跡と理由を表示。差分は10のimpact結果と接続。
旧版の関連付けが現行でも正しいとは限らない。旧版リンク、候補、stale、現行承認済みを区別。差分がないコードでも依存定義/profile変更の影響は別表示。

## 7. レビューパック
対象要求、比較したsnapshot/profile、選択範囲、関連リンク、変更差分、未決/未実行、レビューコメントをHTML/JSON/CSVへ出力できる。画面の色だけに依存しない。出力範囲と秘密情報を確認、外部リンク/原文全文は明示選択。生成物は閲覧用で正本を更新しない。

## 8. 受入
VIS-AT-01: 仕様クリックで既存図の対象elementだけ強調、元配置/接続/幅は不変。
VIS-AT-02: definitionとinstanceの逆引き、複数階層、missingを区別。
VIS-AT-03: タイミングのsignal/cycle範囲を選択しRTL/仕様/パタンへ戻る。
VIS-AT-04: 仕様波形と実測波形、異domainの時点を混同しない。
VIS-AT-05: 仕様/RTL/パタンの旧新版で正しい変更箇所と関連影響を表示。
VIS-AT-06: 未対応のアダプターや存在しないelementを成功と表示しない。
