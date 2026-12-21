# Workbench 内蔵ブラウザ操作記録

scale-selection-phases.json と scale-window-cache.json は選択処理の段階別計測です。後者は原文キャッシュを最大64窓・8MiB、原文対応情報を128窓に拡張した版です。1920×1080の生成データで再選択の仕様表示p95は163.2ms、明示リンクからRTL表示は109.3msでした。仕様表示は150ms目標を超えています。経路別の要求数は当該経路が発生した標本のみの集計です。各段階の時間は並行処理を含み、合算できません。

scale-markdown-cache.json は未選択Markdown行の描画キャッシュと関連範囲の疎な比較を追加した版の計測です。1920×1080の生成データで再選択の仕様表示p95は252.3msでした。150ms目標は未達で、前回計測より遅い結果でした。実ブラウザの改善効果は確認できていません。CPU単体の比較は tests/markdown_render_scale.mjs と evidence/core/markdown-render-scale.json を参照してください。DOM・通信時間は単体比較に含みません。

scale-syntax-reuse.json は表示済みRTLの構文解析結果を再利用する版の生成プロジェクト計測です。1920×1080、各30回で、再選択の明示リンクからRTL表示までのp95は109.1ms、仕様表示は177.8msでした。キャッシュ常駐は保証していません。仕様表示は150msを超え、総合受入は未判定です。先読みの並行化による効果はこの選択計測では分離していません。

workbench-probe.json は tests/inapp_workbench_server.py と tests/inapp_workbench_probe.mjs が収集した操作結果です。DEMO 同期 FIFO fixture を使用しました。

記録の sourceFingerprint は acceptance_audit.evidence_fingerprint() で計算した対象ソースのハッシュです。このディレクトリはハッシュ対象外です。再実行時は次のコマンドでローカルに起動し、表示された URL を Codex の内蔵ブラウザで開きます。

    python tests/inapp_workbench_server.py --port 18992 --report .sael-cache/inapp-evidence-probe.json

報告は当該 viewport の操作検査に限定されます。ブラウザの版、DPR、画面画像、独立した人のレビューは記録していません。全画面サイズや性能目標の受入は未判定です。

artifact-link-probe.json は登録済みRTLへの相対リンクを試験用DOMに配置し、実際の比較タブへの遷移を内蔵ブラウザで確認した記録です。外部URLは開きません。試験サーバーは読み取り専用のため、タブの旧版保存操作は403となり未検証です。

source-pin-probe.json は `--evidence-sandbox` の一時コピーで `?pinProbe=1` を指定し、リンク先の旧版保存成功を確認した記録です。同一要求の共有と並行数は `node tests/source_pin_queue.mjs` と `test_source_archive.py` で別途検査します。

trace-window-probe.json は表示行による関連線の絞り込み後の操作記録です。1万範囲の後方にあるリンクと複数行範囲は `node tests/trace_edges.mjs` で確認しています。

## 複数ファイル・非連続範囲の関連バー移動（C02-C05 #135）

JSON記録なし（手動操作、Claude built-in browserでDEMO-FIFO fixtureを直接操作）。`python serve.py` を起動し、REQ-FIFO-003-A の関連バーを展開して以下を確認した。

- 関連バーは RTL 1範囲・検証3件（VP-FIFO-003-01/02/03）・SVA を個別に集計し、クリック順でも件数表示が変化しないことを確認。
- VP-FIFO-003-01 の CP-01〜CP-03 から「候補・SVA」「候補・テスト」ボタンで、`specs/fifo.md`（仕様）・`rtl/...`（RTL、関連バーの RTL 1範囲経由）・`verif/fifo_sva.sv`（SVA、L17→L21→L26 と非連続）・`verif/fifo_verilator.cpp`（テストコード、L45→L64 と非連続）の4ファイルへジャンプし、各ファイルの正しい行がハイライトされることを確認。
- 関連バーの「次の関連範囲」(F8) で ANC-SVA-A-FULL-REJECT(L17) → ANC-SVA-A-WRITE-HOLD(L21) と非連続に移動した後、SVA グループボタンで比較対象を一旦テストコードへ切り替え、SVA へ戻すと、元のジャンプ先(L17)ではなく F8 で移動した位置(L21/ANC-SVA-A-WRITE-HOLD)が保持されていることを確認（文書切替後の選択位置）。
- 各チェックポイントの role・rationale（前提/刺激、期待値、タイミング）は関連バー展開時のパタン詳細表示にそのまま表示され、順序もJSON（TR-RTL-003-A, TR-VP-003-01〜03）の並びと一致。

不具合は検出しなかった。独立承認・他OS（Linux Chromium 等）・初見利用者観察は未実施。
## 長行・CRLF・Unicode(astral)でのRTL行対応（C10 #136）

JSON記録なし（手動操作、Claude built-in browserでWindows上の隔離fixtureコピーを直接操作）。`tests/workbench_unicode_range_browser.cjs`（PR #7の base/encoding/registered/stale 4ケース）はPlaywright未インストールのため本セッションでは未実行。これを補う追加ケースとして、同じ fixture（examples/sync_fifo）の一時コピー上で次を検証した。

- `rtl/sync_fifo.sv` の既存statement直前に、合体文字でない4バイトUTF-8の astral 文字（U+20000）を含む2413文字の単一行コメントを挿入し、ファイル全体をCRLFへ変換。該当artifact contentHashと対象anchor(ANC-RTL-RD-DATA)のsnapshot(span)を新しい行番号・列番号へ更新した一時コピーをWindows上で新規パス起動（未使用ポート・未索引パスのため実再索引を強制）。
- 要求REQ-FIFO-001からRTL候補の実装traceをクリックし、2413文字行(L50)をまたいでL51の `rd_data <= mem[rd_ptr];` へ正しくジャンプし、ハイライトされた`<mark>`のテキストが文字単位で完全一致することをDOM検査で確認（`#rtl [data-source-line="51"][data-linked] mark` のtextContent）。
- 対象外のanchor（ANC-RTL-WR-ACCEPT、同ファイル内の他要求用、今回は意図的に更新せず）は版不一致として「未解決」表示になり、版競合検出が同じ再索引結果に対して独立に機能していることを確認（既存のstaleケースと整合）。

不具合は検出しなかった。長行・CRLF・astral Unicodeの組合せでも行・列対応は原文と一致した。`python -m unittest test_source_range`（tests/配下、2件）もPASS。

独立承認、Playwrightによる既存4ケースの再実行、Linux/WSL2での再現は未実施。

## 大規模比較の内蔵ブラウザ計測

scale-repeat.json は生成プロジェクトを使った計測結果です。対象ソースの fingerprint は `fe969176780d0afcb4121309eb007696c0ffe873fcc4cdbf366ed5df498225c6` です。入力の実数は要求 10,000、Trace 50,000、Anchor 60,000、RTL 1,000,000 行でした。スナップショット ID は報告内に記録しています。

`python tests/scale_workbench_server.py .sael-cache/scale-p0-bundled --port 18994 --report .sael-cache/scale-browser-repeat.json` で起動し、内蔵ブラウザで `/benchmark` を開きます。入力は `python tests/generate_scale_project.py .sael-cache/scale-p0-bundled --bundle-size 500` と同形式の生成プロジェクトです。生成先は未作成のパスを指定してください。

計測は 3 回の準備後、30 回の選択と同じ順序の再選択を行います。対向 RTL は明示的なリンククリックから計測しています。iframe は 652×677、DPR 1 でした。再選択時のキャッシュ常駐は保証していません。初期表示は 1 回の値で、10,000 行ファイルの非キャッシュ操作は未測定です。1920×1080 の P0 受入は未判定です。

## 1万行ファイルを開く計測

scale-open.json の対象ソース fingerprint は `c4c7a28f6eb9de76ead6b4b5a23e289893a8c743e292435d7eb4486e08f0da52` です。上記サーバー起動時の `--report .sael-cache/scale-open.json` を指定し、内蔵ブラウザで `/open-benchmark` を開きます。

各回で iframe の Workbench を再読込し、ファイル選択から対象行の描画通知までを30回測定しました。対象は生成プロジェクトの `rtl/short.sv` で、10,000行を確認しました。Core と OS のキャッシュは温まる場合があります。p95 は 102.5ms でした。画面は 652×677、DPR 1 で、標準解像度での正式受入は未判定です。

## 初期操作可能表示

scale-startup.json の対象ソース fingerprint は `04e09296aba981ff6c3c3c94684b649a27c8dd02c94d42eec385083b7c0b7575` です。同じ基準プロジェクトを使用し、`/startup-benchmark` を内蔵ブラウザで開きました。navigation 開始から同一要求の両ペインが描画通知を出すまでを30回測定しています。索引済みサーバーとブラウザのキャッシュは温まる場合があります。652×677、DPR 1 で p95 は 781.3ms でした。標準解像度での正式受入は未判定です。

## デスクトップサイズでの再計測

scale-startup-desktop.json、scale-open-desktop.json、scale-repeat-desktop.json の対象ソース fingerprint は `032704f473897859ee34148b571e3bbd15d5dd68b4338295185d04389ad76960` です。内蔵ブラウザの iframe を 1920×1080 CSS px、DPR 1 に設定しました。初期表示 p95 1045.2ms、1万行ファイル表示 p95 234.4ms でした。各30回です。

繰り返し選択後の明示リンククリックから RTL 描画までは p95 149.7ms でした。生成リンクは未承認のため、承認済みリンクの自動 Follow を要求する B02 の合格証拠には使用できません。キャッシュ常駐と実ディスプレイ全体の解像度も保証していません。

## RTL 構文状態の先読み後

scale-context-run1.json と scale-context-run2.json は構文前後状態の版付きキャッシュ導入後の2回の計測です。対象ソース fingerprint は `aa0e03b0139272f53627eb90045ee7d4cade6bf7b8e6600d70ad8bde93f61571` です。1920×1080 の繰り返し明示クリック p50 は89.0ms、88.8ms、p95 は152.4ms、148.9ms でした。導入前の1回は p50 113.7ms、p95 149.7ms でした。交互実行による比較ではなく、p95 改善は確認できていません。

## C07: Follow・履歴の手動確認（Issue #133, REM-005 / AT-006 / AT-019）

基準は origin/main の `4db477c`、Windows 10、内蔵ブラウザ、`serve.py` の標準プロジェクト（DEMO-FIFO / default）です。`tests/viewer_browser_history.py` は Playwright が必要で、この環境には無いため実行していません。以下は手動操作の結果です。

- Follow OFF にすると URL の `follow=1` が外れ、仕様ペイン(400px)とRTLペイン(700px)を別々にスクロールでき、一方の操作で他方は動きませんでした。
- Follow を再度 ON にした直後、両ペインの位置は変わりませんでした（400 / 700）。ボタンは ON 表示になります。
- 別の要求（REQ-FIFO-001）を選ぶと履歴が1件増え、ブラウザの戻るで REQ-FIFO-003-A と Follow OFF の状態に戻り、進むで REQ-FIFO-001 に戻りました。作業タブの選択は保持されました。
- 観察: Follow を ON に戻しただけではURLに `follow=1` は反映されず、次の選択で反映されます（app.js の「次の選択で再開」の意図どおり）。その間に再読込すると Follow は OFF に戻ります。仕様判断が必要なため、変更していません。
- 未実施: 検索→マトリクス→戻る→再開の全経路、profile 切替、Edge、独立受入。AT-006 / AT-019 は未受入のままです。

## 動作組合せ候補ダイアログ（#167 / D14, キーボードとライト/ダーク）
- 実ブラウザ（built-in browser, 2560x1440 エミュレーション）で確認。キーボードのみ: ツールメニューの summary で Enter → Tab Tab Enter でダイアログを開く → Tab 順は 閉じる → 時間関係 → 仕様不足のみ → CSV → JSON → …、Space でチェック切替（表が再描画）、Escape で閉じてメニューへフォーカス復帰。
- 欠陥を発見・修正: 全体の `input{writing-mode:vertical-lr;height:100%}`（分割ハンドル用）がダイアログの checkbox に及び、高さ 1440px でレイアウトが崩れ、本体が空白に見えた。`.decision-preview` / `.interaction-preview` の input/select をフォームコントロールへ戻した（修正後 13x13px、決定表ダイアログも同様に確認）。
- `interaction-preview-dark-2560x1440.jpg`（ダーク）、`interaction-preview-light-2560x1440-gaps-checked.jpg`（ライト、Space で「仕様不足のみ」ON）。
- 未確認: CSV/JSON のダウンロード実行（ボタンまでの Tab 移動のみ）。

## 関連範囲索引の規模別計測

[原文順](trace-index-source-scale.json)と[順不同](trace-index-shuffle-scale.json)は
Edge で10万範囲を3回ずつ構築した探索的計測です。原文順の p50 は約303ms、
順不同は約610ms でした。基数ソート導入前の順不同は約867ms でした。
交互計測ではないため環境差を含みます。構築中のタイマーと描画フレーム、取得結果の一致も確認します。
HTTP、原文描画、実プロジェクトの計測は含みません。3回の p95 は参考値で、
P0 の30回計測の代替にはなりません。

```sh
python -B tests/browser_trace_index_scale.py --samples 3 --order source
python -B tests/browser_trace_index_scale.py --samples 3 --order shuffle
```
