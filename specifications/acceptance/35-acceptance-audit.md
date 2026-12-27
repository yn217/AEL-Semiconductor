# 35 受入証跡の確認

## GUI-029 義務レビューの入力

`python -m sael.core.gui_obligation_review decisions.json` は、固定した Issue 原文と候補に対する人間の判断を検証し、義務候補と未処理 ID を JSON で出力する。`decisions.json` は判断の配列とする。各判断には `candidateId`、`revisionDigest`、`provenance: human_approval`、`reviewerType: human`、`reviewerId`、`result: approved`、`reason` を指定する。

候補を分割する場合は `disposition: split` と `obligations` を指定する。各義務は `validate_obligation` の必須項目を持ち、`specIssueId` と `specRevision` を候補に合わせ、`sourceAnchor` に候補 ID、`reviewState` に `PROPOSED` を指定する。除外には `disposition: excluded` と理由を指定する。等価性は `equivalenceLinks` の `from`、`to`、`reason` で別途記録し、義務を統合しない。

出力は原文の網羅性、試験実行、承認を証明しない。候補にない規則の棚卸しと独立レビューを完了するまで分母は暫定とする。

GUI Gate の G0 は `provisional: false` に加え、基準版の `denominatorReview` を要求する。人間の承認記録に `scopeComplete: true`、基準の `commitSha`、`specRevision`、`fixtureDigest`、`obligation_set_digest` で計算した `obligationSetDigest` を含める。義務の変更後は再レビューが必要となる。

## 1920×1080 内蔵ブラウザ画面記録

同期FIFOのDEMO fixtureを内蔵ブラウザで操作し、指定viewportで取得した画面を掲載する。
RTL照合はREQ-FIFO-002の未承認候補表示、複数範囲はREQ-FIFO-003の子要求経由候補を使用した。
RTL/SVAは左にRTL原文を手動で開き、右にSVA候補を表示した。決定表は未承認候補評価を使用した。

|画面|ライト|ダーク|
|---|---|---|
|仕様・RTL|[画像](../../evidence/browser/accept-1920-spec-rtl-light.jpg)|[画像](../../evidence/browser/accept-1920-spec-rtl-dark.jpg)|
|仕様・検証パタン|[画像](../../evidence/browser/accept-1920-spec-pattern-light.jpg)|[画像](../../evidence/browser/accept-1920-spec-pattern-dark.jpg)|
|RTL・SVA|[画像](../../evidence/browser/accept-1920-rtl-sva-light.jpg)|[画像](../../evidence/browser/accept-1920-rtl-sva-dark.jpg)|
|複数範囲|[画像](../../evidence/browser/accept-1920-multi-link-light.jpg)|[画像](../../evidence/browser/accept-1920-multi-link-dark.jpg)|
|決定表候補|[画像](../../evidence/browser/accept-1920-decision-light.jpg)|[画像](../../evidence/browser/accept-1920-decision-dark.jpg)|
|ナビ折畳み|[画像](../../evidence/browser/accept-1920-nav-collapsed-light.jpg)|[画像](../../evidence/browser/accept-1920-nav-collapsed-dark.jpg)|

画面記録は候補の承認、実行PASS、独立した受入レビューを証明しない。

|模擬入力の状態|ライト|ダーク|
|---|---|---|
|義務未登録|[画像](../../evidence/browser/accept-1920-status-missing-light.jpg)|[画像](../../evidence/browser/accept-1920-status-missing-dark.jpg)|
|現行 FAIL|[画像](../../evidence/browser/accept-1920-status-fail-light.jpg)|[画像](../../evidence/browser/accept-1920-status-fail-dark.jpg)|
|旧版 PASS|[画像](../../evidence/browser/accept-1920-status-stale-light.jpg)|[画像](../../evidence/browser/accept-1920-status-stale-dark.jpg)|

上記は内蔵ブラウザの1920×1080画面記録。`python tests/inapp_status_server.py` で隔離したDEMO入力を配信できる。EDA実行は行っていない。操作録画の独立受入確認は別途必要。

AT-022 の追加画面では REQ-FIFO-002 の仕様・RTL候補を表示した。1280×720 では関連範囲への移動を操作した。ブラウザの125%・150%ズームは未確認。

|画面幅|ライト|ダーク|
|---|---|---|
|1280×720|[画像](../../evidence/browser/accept-1280-spec-rtl-light.jpg)|[画像](../../evidence/browser/accept-1280-spec-rtl-dark.jpg)|
|2560×1440|[画像](../../evidence/browser/accept-2560-spec-rtl-light.jpg)|[画像](../../evidence/browser/accept-2560-spec-rtl-dark.jpg)|

2560×1440 は設定viewport。内蔵ブラウザの保存画像は幅2372pxで、全幅の画像証跡としては不足する。

短い画面で仕様ペインが高さ0になる問題を修正した。`python tests/inapp_responsive_server.py` のURLを内蔵ブラウザで開くと、3画面サイズ、100/125/150%相当のCSS viewport、両テーマの18条件を検査する。[結果](../../evidence/browser/responsive-css-after.json)はペイン寸法とページ横幅を確認する。実際のブラウザズーム操作、全操作の視認性、独立レビューは未確認。

大規模な検証パタンの前提・刺激・期待結果は、各20件ずつ表示します。
RTL併記とパタン詳細の双方でページ移動でき、選択した期待結果に対応するページを開きます。
実行証跡画面のパタン・チェックポイント選択も20件ずつ表示します。
合成パタンを用いたブラウザ確認は `python tests/browser_pattern_sections.py` で実行できます。
ライト・ダーク画像は `SAEL_UI_EVIDENCE` に出力先を指定すると保存されます。

AT-004 の切替後スクロール保持は `python tests/browser_compare_scroll.py` で確認できます。
同期FIFOのローカルサーバーを起動し、RTL・パタン・SVAを切り替えて左の要求と位置を照合します。
既定は Edge です。別の Playwright ブラウザは `--channel` で指定します。

試験実行時は環境、コマンド、開始・終了時刻を記録する。終了時にソース指紋を再計算し、不一致なら非0で終了して証跡を無効とする。指紋にはAPI・DB契約、RTLスコアボード、画像も含む。試験成功は独立した受入承認を意味しない。

`tests/contracts/acceptance-evidence.json` は docs/05 の AT と docs/07 の UIA に対応する試験候補を記録する。参照先の試験は受入条件の一部を検査する場合がある。試験成功だけで受入済みにはしない。

```powershell
python acceptance_audit.py
python acceptance_audit.py --run AT-007 --report .sael-cache/at-007.json
```

既定では参照先とIDの整合だけを確認する。指定IDの試験だけを実行できる。JSONには終了コード、実行時刻、ソースツリーの指紋を記録する。指紋対象はリポジトリの Python、UI、スキーマ、文書、試験、FIFO fixture の対象拡張子のファイルで、生成キャッシュとベンチマーク出力は除外する。

`test_*.py` の unittest 実行では実行数、skip、失敗、エラー、期待失敗、予期しない成功を記録する。0件または skip 等を含む実行は `executionComplete=false` とし、監査コマンドは非0で終了する。ブラウザ等の単独スクリプトは終了コードのみを記録する。どちらも受入承認を意味しない。

受入判定には操作全体、対象版、実行環境、PR、独立レビューの照合が必要。現在の一覧はすべて未承認。AT-028 は M4、AT-029 は M3 の範囲で、MVP 判定時は段階を明記する。UIA-10 の操作録画と独立レビューの PR 添付は未確認。

1920×1080 の操作画像と録画は `python tests/capture_workbench_evidence.py` で取得する。既定の保存先は `.sael-cache/ui-evidence/mvp`。DEMO FIFO を使用し、テーマ別の画面と操作時刻を記録する。欠落・stale・FAIL の画面は `python tests/capture_workbench_states.py` で隔離した模擬入力から取得する。保存先は `.sael-cache/ui-evidence/status`。実際の EDA 結果と独立レビューは別途必要。

`capture.json` はスナップショット ID、ソースツリー指紋、画像と録画の SHA-256 を記録する。取得中にソースツリーが変わった場合は証跡の確定を中止する。UIA-10 の PR 添付と独立レビューは未実施。

## 内蔵ブラウザでの操作確認

外部ブラウザを起動せずに確認する場合は `python tests/inapp_workbench_server.py --report .sael-cache/ui-evidence/inapp-probe.json` を起動し、表示されたURLをCodexの内蔵ブラウザで開く。仕様選択、RTL候補、Follow、テーマ、固定、パタン併記、SVA切替を実画面のDOM操作で検査する。結果にはviewportとsnapshot IDを記録する。画面画像や独立レビューの証跡は生成しない。

比較ペインの表示幅と独立スクロールも実画面で検査する。受信側は起動時のソース指紋と受信時の指紋、公開snapshot IDを照合し、不一致を成功として記録しない。

版競合の画面確認には `--review-sandbox` を追加する。元fixtureを一時ディレクトリに複製し、複製へのレビュー保存を許可する。画面プローブが旧版を再送し、実際の409応答を画面に渡す。終了時に一時コピーを削除する。通常の起動では書き込みを許可しない。

## AT-007：100連続選択と原文応答の逆順再生

既存の `viewer_selection_burst.py` は一定遅延のEdge試験。逆順の対照は `node tests/workbench_selection_reverse_browser.cjs` で別に実行する。Pythonの製品依存とNodeのPlaywright/Chromiumが必要。既存のPlaywrightモジュールや実行バイナリを指定する場合は `PLAYWRIGHT_MODULE` または `CHROMIUM_EXECUTABLE` を設定可。

同期FIFOを一時コピーし、要求の後ろだけにウィンドウ読込を強制する行を加える。実HTTPの原文応答をブラウザ内で保留し、100回切り替えてから、最終要求を先に、残りを逆順に解放する。通信側だけでabortを無視するため、古い応答が実際に到着した場合を検査できる。最終要求の選択行は別の無介入セッションと照合する。

[2回のLinux Chromium記録](../../evidence/browser/selection-reverse-at007.json)は原文読込への対照。全種類のAPI遅延やWindows Edge、独立受入は含まない。
