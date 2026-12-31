# 17 回路図・タイミングチャート・差分レビュー統合仕様 v0.3

M4: 回路図/タイミング連携。M3: 変更影響・左右差分。既存ツールのデータ形式は未調査のため、以下をSAEL側のアダプター契約案とする。既存リポジトリを勝手に変更しない。

## 1. 原則
仕様、RTL、検証パタンだけでなく、設計者が既に作成したブロック図、動作説明図、タイミングチャート、検証波形を同じWorkbenchで閲覧する。既存成果物を正本として維持。トレースの選択によって回路を再配置/再描画しない。図面が未登録なら未登録と表示。AIで生成した図をRTLから抽出した事実と混同しない。

## 2. 回路図アダプター
Artifact metadata: diagramId, schemaVersion, sourceRevision, profileId, rendererVersion, availableViews。
Element metadata: elementId, kind(module/instance/port/net/junction/annotation), parentId, definitionRef?, instanceRef?, connectedEndpoints?, bbox?, label?, width?。
対応リンクのtargetはdiagramId+viewId+elementId+revision。SVG DOMの連番や見かけのラベルだけに依存しない。編集後ID維持、要素削除はmissing、階層移動は候補再解決。
選択API: revealElements(ids, viewportPolicy), selectElements(ids), getSelection(), getElementMetadata(ids), getCapabilities()。描画形式は既存レンダラーの埋込または読み取り専用静的SVG+element mapping。静的画像のみの場合は矩形アンカー精度と表示制限を明示。連携プロトコルは契約試験後決定。

契約候補（未採用）: `tests/contracts/check_diagram_editor_roundtrip.py` は読み取り専用の固定mockエディタで、targetにdiagramId・viewId・elementId・revision・contentHashを持たせて往復を試す。旧revisionのtargetはversionMismatch、存在しないIDはmissingとして成功扱いしない。原文ハッシュ未更新の編集はstaleで関連付けなし。削除要素は missingElementIds に分離し、当該要素への関連取得を空にする。残りの図と有効な関連は表示する。実エディタとの相互運用と階層移動時の候補再解決は未実測。

REM-046 の版固定選択往復は `python -B tests/contracts/check_diagram_editor_roundtrip.py DiagramEditorRoundTrip.test_version_pinned_selection_resolves_through_workbench` で再現できる。`sync_fifo` の登録SVGを読み、mockの選択を snapshotId・profileId・contractVersion とともに Workbench の `POST /api/v1/diagram/selection-resolve` に返す。固定IDの要求リンク、旧版・欠落・別図の分類を確認する。この試験は固定mockと製品APIの接続確認で、実エディタの版付きプロトコル採用や独立受入を示さない。階層移動の候補再解決は未対応。

## SVG 読み取りアダプター

実装では要求に対応する要素を強調するとき、表示範囲内にあればズームと位置を維持します。
範囲外ならズームを維持して表示位置を移動します。密な図では先頭32要素まで表示位置を確認し、
該当がなければ最初の要素を表示します。SVGの配置と要素は保持します。
`python tests/browser_diagram_paint.py --url <ローカルURL> --channel msedge` で
同期FIFOのズーム後の移動とSVG要素の保持を確認できます。

登録済みの `diagram` Artifact に `diagramView` を追加すると、SVG の安定した要素IDを仕様・原文アンカーに紐付けられる。例は `examples/sync_fifo/.sael/ART-FIFO-DIAGRAM.json` と `specs/fifo-diagram.svg`。図面本体は変更しない。

```json
{"viewId":"fifo-functional","elements":[
  {"elementId":"write_gate","anchorIds":["ANC-RTL-WR-ACCEPT"],"requirementIds":["REQ-FIFO-003-A"]}
]}
```

Workbench の「回路図」で表示し、拡大・移動、要素選択、仕様選択に連動した強調、原文への移動を利用できる。原文ハッシュが変わった図の関連付けは無効にする。SVGは4 MiB、20,000要素まで。外部参照、スクリプト、埋込画像、未対応タグ・属性を含むSVGは拒否する。既存レンダラーの直接埋込と自動配置は未対応。

## 3. 回路図の比較ビュー
左=仕様/RTL/検証パタン、右=元回路図。元図は固定、該当するmodule/port/netの色や輪郭を強調。非関連要素は必要に応じて薄く表示し元配置は不変。バス幅、端子向き、階層情報を保持。配線や矢印を追加してフローチャート化しない。
選択時は該当要素が視界内ならズームを維持、画面外なら必要最小限の移動。複数階層にまたがる場合は階層別件数と関連要素一覧。パンくず、親/子階層、戻る/進む、zoom fit。元図を表示するモードと選択強調モードを切替。選択したnetから関連RTL宣言/接続/ドライバと仕様へ移動。
同じmodule定義を4instanceで用いる場合、定義リンクとinstanceリンクを別表示。instanceに特有のparameter/信号幅を混同しない。

## 4. タイミングチャート・波形アダプター
Artifact metadata: timingId, sourceRevision, profileId, provenance(specification/illustrative/simulation/formal), timeUnit, clockDomains, signals, events。
Signal: signalId, displayName, hierarchicalPath?, width, domainId, valueEncoding。
Event/Range: eventId, signalIds, start/end, unit, clockDomain?, phase?。サイクル区間はclock domainと結合し、波形時刻と仕様サイクルを根拠なしに同一視しない。4-state、バス、未知/未観測、圧縮範囲を表示。waveform実測のファイルhash/run IDを保持。
選択API: revealRange(signalIds, interval), selectRange, getSelection, getCapabilities。100信号×500cycleを初期契約fixture候補、長時間の実波形は窓単位で取得。VCD/FST/商用波形への対応は別アダプター検証とする。

## Timing Chart のローカル読み取り

Workbench の Timing Chart から `.tcd` v2 を選択できる。ファイルはブラウザ内で読み取り、保存や外部送信は行わない。形式は [Timing Chart Editor の DATA_FORMAT](https://github.com/yn217/Semiconductor-Timing-Chart-Editor/blob/main/timing-chart-v2/docs/DATA_FORMAT.md) を参照した。binary/bus/state/logic/pulse の変化点、event の時点、注記と、初期値が非活性の時計を表示する。時計の有効条件と抑止周期は可視区間内で評価する。正のphaseは [WaveDromの描画規則](https://github.com/wavedrom/schema/blob/master/WaveJSON.md) に従い表示を前進させる。未対応信号は件数を表示する。シナリオ、時間軸の折畳みは未対応。入力上限4 MiB、表示32信号、可視変化点5,000件。RTL検索には保存済みの source.signalName を優先する。

信号名からRTL検索へ移動できる。名前一致は対応の証明を意味しない。図のsource-timeとRTLクロック、実測VCDのtickは自動同期しない。外部エディタとの選択往復は未実装（固定mockの契約候補のみ、下記参照）。版固定の対応付けは製品の一部として `timing_binding.py` に実装済みだが、実エディタとの相互運用は未確認。確認には `node tests/timing_chart.mjs` を使用する。

### Timing Chart 対応付けの記録（REM-047）

区分: 製品の一部は `timing_binding.py` と `POST /api/v1/waveform/timing-binding`。`tests/contracts/check_timing_editor_roundtrip.py` は読み取り専用の固定mockによる契約候補（未採用）であり、実Timing Chart Editorの仕様・正式採用・独立受入ではない。

対象版: binding の `timingId`、`sourceRevision`、`contentHash`、`waveHash`（VCD索引の `meta.hash`）、`runId`、`clockDomains`（`period`、`origin`、`timeUnit`）、`signals`（`signalId`、`wavePath`、`width`、`domainId`）。要求の `revision` と `contentHash` が一致しない場合、または `waveHash` が索引と一致しない場合は `versionMismatch` で、窓を返さない。

入力: 順方向は `request`（`timingId`、`revision`、`contentHash`、`signalIds`（1〜32件、重複なし）、`domainId`、`cycleStart`、`cycleEnd`）。逆方向は `reverse`（`waveSignalId`、`tick`、`domainId`）。HTTPでは `snapshotId`、`artifactId`、`binding` を併せて送る。

出力の状態: `ok`、`versionMismatch`、`missing`、`domainOrSignalMismatch`、`unsupported`（不明なclockDomainまたはtimeUnit不一致）、`outOfRange`、`invalidRequest`。成功時は `start`、`end`（VCD tick、両端含む）と `signals[].waveSignalId` を返し、`/api/v1/waveform/{snapshot}/{artifact}` の窓取得へ渡す。

再現コマンド（対象版: 本コミット時点の作業ツリー）:

```powershell
python -m unittest discover -s tests -p test_timing_binding.py
python -m unittest discover -s tests -p test_timing_binding_http.py
python -m unittest discover -s tests/contracts -p check_timing_editor_roundtrip.py
```

実行結果: 4件、3件、5件がすべて OK（正常系と、版不一致・未知ドメイン・範囲外・不正入力の異常系を含む）。

固定mockの選択を製品の `resolve` / `reverse` に接続する確認は `python -B tests/contracts/check_timing_editor_roundtrip.py TimingEditorRoundTrip.test_editor_selection_uses_product_binding_in_both_directions` で再現できる。1件 PASS。両端はサイクル境界のtickを表す。版不一致と別ドメインを拒否する。実エディタの通信や独立受入は未確認。

未対応範囲: 実Timing Chart Editorとの選択往復と相互運用、編集エディタへの書き込みや再描画、階層移動時の候補再解決、ブラウザでの実操作確認、別OSでの確認、独立レビュー。

時計が無効な区間は次の有効化時刻へ直接移動して表示する。長い無効区間を周期ごとに展開しない。表示上限に達した場合は未表示区間を明示する。

VCD信号一覧は `nextAfter` の信号IDを `after` に渡して続きを取得できる。検索条件を変えた場合は先頭から取得する。従来の `offset` も利用できる。両者の同時指定は拒否する。信号一覧と波形取得の通信は独立して取消・更新する。

表示中の選択信号について、表示区間内の前後の変化点へカーソルを移動できる。複数信号では最も近い変化点を選ぶ。時計は周期と有効条件から変化点を求め、全周期を展開しない。`python tests/browser_timing_navigation.py` でローカルファイルの操作を確認する。

`timing` Artifact を登録すると、登録済みチャートから内容ハッシュを固定して開ける。行を192行ずつ取得し、版競合時は表示を中止する。4 MiB、200,000行、サーバーの行取得上限の範囲で利用できる。登録はチャートと要求の承認済み関連を意味しない。確認には `node tests/timing_source.mjs` と `python tests/inapp_workbench_server.py --timing-sandbox` を使用し、内蔵ブラウザで表示 URL に `?linkProbe=1&timingRegisteredProbe=1` を付ける。合成チャートは一時コピーにのみ登録する。

## VCD の読み取り専用ビュー

VCD をプロファイル対象の Artifact として登録し、Workbench の「波形 VCD」から開く。原本は変更しない。初回はバックグラウンドで SQLite 索引を作成し、内容ハッシュごとに再利用する。索引は停止できる。信号名検索は100件単位、選択は最大32信号、区間内の変化は最大5,000件。上限時は区間を狭める。

4-state値、ベクタ、別名、時刻単位、カーソル値を表示する。real/string値は未対応として件数を表示する。登録された EvidenceRun がある場合は実行ID・profile・鮮度を表示する。信号から現在のRTL原文検索へ移動できる。tickと仕様上のcycleの対応は推定しない。期待値との一致判定には別途checker証跡を使用する。

変化数または転送量の上限で省略した信号は、最初の省略 tick 以降を未観測と表示する。同一 tick に複数変化がある場合も、部分取得した値を確定値として表示しない。

カーソルは tick の入力と前後の観測変化への移動に対応する。操作試験は `python tests/inapp_workbench_server.py --wave-sandbox` を起動し、内蔵ブラウザで表示された URL を開く。合成 VCD は一時コピーにのみ登録する。

信号から RTL 原文を検索し、検索結果の「一致範囲の関連要求」で登録済みアンカーを逆引きできる。列位置を含む一致範囲と重なるアンカーを対象とする。複数の要求がある場合は一覧から選ぶ。名前検索は階層や波形と RTL の同一性を保証しない。関連付けがない場合は関連なしと表示する。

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

現行スナップショットの要求を指定した CLI 出力を利用できる。要求文、受入条件、リンクの範囲・理由・現行レビュー、検証状態を含む。原文ファイル全体や旧版差分は含まない。CSV はリンクと検証状態を行種別で区別する。既存ファイルの上書きと sidecar 内への出力は拒否する。出力には設計情報が含まれるため共有先を確認する。

Workbench の「レビュー出力」から選択中の要求を初期値として、要求 ID と形式を指定してファイルを取得できる。試験は `python tests/viewer_review_export.py`。

```powershell
python sael.py --project examples/sync_fifo export-review --requirement REQ-FIFO-003-A --kind html --output review.html
```

`--requirement` は複数指定できる。形式は html、markdown、json、csv。検証 run を指定する場合は `--run` を使用する。

## 8. 受入
VIS-AT-01: 仕様クリックで既存図の対象elementだけ強調、元配置/接続/幅は不変。
VIS-AT-02: definitionとinstanceの逆引き、複数階層、missingを区別。
VIS-AT-03: タイミングのsignal/cycle範囲を選択しRTL/仕様/パタンへ戻る。
VIS-AT-04: 仕様波形と実測波形、異domainの時点を混同しない。
VIS-AT-05: 仕様/RTL/パタンの旧新版で正しい変更箇所と関連影響を表示。
VIS-AT-06: 未対応のアダプターや存在しないelementを成功と表示しない。
