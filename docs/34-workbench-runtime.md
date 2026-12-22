# 34 比較ビューの動かし方と大容量処理

Inspector と関連マップは最初に開く操作でモジュールを読み込む。Inspector は読み込み中に要求が変わった場合も最新の選択を表示する。読み込み失敗時は再試行できる。

検証マトリクスは初回20行までを生成し、行追加の処理時間に応じて次フレームの行数を増減する。最大80行とし、選択や検索が変わった場合は残りの追加を中止する。計測対象は行生成と DOM 追加で、ブラウザのレイアウト・描画時間は含まない。

描画計測を有効にすると、マトリクスの初回・検索/絞り込み・ページ移動について、worker 応答までの時間と行追加後の2フレームまでの時間を別々に記録する。検索は入力時点から計測し、150ms の入力待機を含む。途中で別の操作に置き換わった描画は記録しない。

範囲全体の逆引きでは、Core は一致アンカーを順次集約する。
ページ表示に必要な座標の整列や全一致リストの複製は行わない。
対象試験は `test_selection_ranges.py` の sparse / dense 集約検査。

同一原文版の行ブロックを同時に構築する場合、読み取りと位置索引の構築を
共有する。失敗時は待機要求にも例外を返し、次の要求で再構築できる。
版の確認は各ペインの読み取り時にも行う。
`test_source_line_blocks.py` で並行構築と失敗後の再試行を確認する。

「RTL / 検証パタン」プリセットでは左に RTL、右に検証パタンを表示する。
承認済みリンクがある場合は要求切替に追従する。切替先に承認済みリンクが
ない場合はその旨を表示する。候補がある場合は「候補 RTL を表示（未承認）」で
明示的にプレビューできる。要求切替時は候補表示を解除する。比較元の RTL を
ファイル選択で指定することもできる。手動指定したファイルは自動追従しない。
操作試験は `python tests/browser_linked_rtl_pattern.py` と
`python tests/browser_rtl_pattern_preset.py` で確認できる。

RTL表示中の「パタン併記」で、仕様・RTL・検証パタンを同時に参照できる。期待結果を選択すると対応SVAの周辺原文を併記する。SVA表示へも移動できる。比較ペインの内幅が620px以上ならRTLとパタンを左右に配置し、それより狭い場合は上下に配置する。分割位置やナビの表示に応じて切り替わる。RTL固定中は固定対象とパタンの要求が異なる場合に注記する。

期待結果の実行証跡はprofileとsnapshotに固定して取得する。旧版・DEMO・無効な実行の結果は現行PASSに数えない。複数の現行実行がある場合は各結果を表示し、自動で一つを選ばない。

操作回帰のブラウザ試験は `python tests/viewer_compare_patterns.py` で明示的に実行できる。

## 合成負荷プロジェクトとCore計測

docs/05 の規模を再現する生成器は既定で要求1万件、Trace 5万件、RTL 100万行、別RTL 1万行を作る。リンク配置はseedで固定する。出力先は存在しないディレクトリを指定する。多数のJSONファイルを生成するため、空き容量と生成時間を確保する。

```powershell
python tests/generate_scale_project.py ../sael-scale-bench --seed 42
python tests/workbench_scale.py ../sael-scale-bench --samples 30 --seed 42 --report ../sael-scale-report.json
```

生成器は既定で1ファイル1レコードを出力する。拡張形式の測定には
`--bundle-size 500` を指定する。各ファイルは4 MiB以下に分割する。
拡張形式を生成した場合、測定コマンドにも `--allow-bundles` を指定する。

計測は隔離したソース索引キャッシュでの初回ロード、増分ロード、Browse索引構築、要求ウィンドウ・影響・範囲・逆引き・原文取得のp50/p95/maxを記録する。ブラウザ描画とHTTP遅延は計測対象外。小規模確認には生成器の `--requirements`、`--rtl-lines`、`--short-lines` を指定できる。

ブラウザ計測は明示的に実行する。PlaywrightとChromiumが必要。

```powershell
python tests/browser_scale.py ../sael-scale-bench --samples 30 --report ../sael-browser-report.json
```

要求選択から仕様描画まで、候補リンクの明示選択からRTL描画まで、両操作の合計、スクロール窓の更新時間を個別に記録する。生成データのリンクは候補なので、計測時に関連バーを明示操作する。DOM更新後の2回のanimation frameを描画の目安とし、ローカルHTTPを含む。ChromiumのJSヒープ、DOM数、long taskも記録する。画面側の計測通知はURLの `metrics=1` 指定時だけ有効になる。イベント手順は `node tests/browser_scale_harness.mjs` で検査できる。旧計測値とは操作範囲が異なる。

## 起動と診断

Python 3.10 で動作確認。リポジトリのルートで次を実行する。Web 資材は同梱している。サーバー起動後は外部接続を必要としない。

```powershell
python -m pip install -r requirements.txt
python sael.py --project examples/sync_fifo index --dry-run
python sael.py --project examples/sync_fifo index
python sael.py --project examples/sync_fifo serve --port 8765
```

[比較ビュー](http://127.0.0.1:8765/) を開く。ポート使用中なら空いている番号を指定して画面のURLも変える。Ctrl+C で停止。別の既存プロジェクトには sael.project.yaml とスキーマに従った sidecar が必要。単に RTL フォルダを指定しても要求は生成されない。

CLI の `serve` は起動後にローカルURLをブラウザで開く。自動起動を抑止する場合は `serve --no-open` を指定する。ブラウザ起動に失敗してもサーバーは継続し、端末のURLからアクセスできる。

```powershell
python sael.py --project examples/sync_fifo check
python sael.py --project examples/sync_fifo --format json check --strict
python sael.py --project examples/sync_fifo inspect REQ-FIFO-003-A --depth 2
python sael.py --project examples/sync_fifo --format json inspect CMP-FIFO
python sael.py --project examples/sync_fifo trace rtl/sync_fifo.sv:26:3
python sael.py --project examples/sync_fifo contract rtl/sync_fifo.sv --line 26
python sael.py --project examples/sync_fifo evidence inputs
```

同期 FIFO は 164 レコード、39 アンカー、66 リンクの評価用ドラフト。承認待ちの TRC-001 は通常検査で警告となり、strict では終了コード 1 になる。構成やスキーマの異常は 2。検証証跡を取り込むときは evidence import MANIFEST --dry-run で入力を確認する。保存時は --dry-run を外す。コマンドの digest は実行側から受け取り、実際の EDA コマンドは再実行しない。

Componentの `extensions.semiconductor` v1 は比較ビューの「RTL interface」カード、`inspect CMP-FIFO`、`/api/v1/entities/CMP-FIFO` でprofile適用後の型付きparameter、port幅、clock周波数、ANSI module portの名前・方向・幅照合を確認できる。`rtlTopModule`/`rtlInstancePath`を指定したComponentはorderedSourcesから明示したhierarchyを追い、named port集合とinstance parameter値も照合する。大容量snapshotでは選択要求に割り当てられたComponentだけをwindow hydrationし、port比較表示は差異を優先して最大100行に制限する。RTL対象は `rtlArtifactId` と `rtlModule` で指定し、幅式は限定AST文法で安全に評価する。実signal expressionのelaboration、Operation/Invariantの評価、CDC/STA証明はこの実装に含まれず、型付きmodelだけで設計正当性を主張しない。

## 画面操作と更新

「関連線」で選択中の仕様と比較対象の可視範囲を結ぶ線を切り替える。線は選択全体の関係を表す。個々の範囲と根拠は関連バーから確認する。ブラウザの戻る・進むと画面内の矢印は同じ比較履歴を使用する。履歴は画面内で最大128件保持し、失われた場合はURLの識別子から再読込する。

関連バーの「根拠」は同一範囲に複数のリンクがある場合も20件ずつ表示する。大規模プロジェクトでは固定snapshotの `impact-reasons` APIで取得し、ページ結果を上限付きで再利用する。

「関連マップ」は現在読み込んだ索引の仕様、RTL範囲、検証パタン、SVA/checkerを表示する。カードから比較画面の該当箇所へ移動できる。RTLは先頭12範囲、パタンは先頭8件、検証範囲は最大12件を表示する。パタンには所属要求IDを表示し、子要求のものを選ぶとその要求へ移動する。子要求の探索は最大128件。全件は関連バーと検証画面で確認する。プロジェクト画面では起動時のプロファイル、索引状態、表示設定を確認できる。

- 実装候補は関連バーから明示選択して開く。「承認リンクを追従」は承認済み範囲を自動表示する。親要求のリンクは直接と子要求経由を分けて数える。共有範囲は一度だけ表示する。例として REQ-FIFO-003 は直接 0、子経由 3、4 範囲になる。
- 同じ RTL 行に複数の要求が対応する場合は画面下の ID から選ぶ。「RTL 固定」で今のコードを残し、左の仕様を切り替えられる。
- 範囲をドラッグし「関連付け」を押すと、行・列を扱う弱いアンカーを提案できる。列は 1 始まり、末尾を含めない。記録先はプロジェクトの sidecar 配下。レビューも履歴として追記する。テストには作業用コピーを使う。
- 版競合時は古い確認を流用できない。「最新版を読み込む」で変更内容を再確認する。ファイルが移動・更新された場合に、古い座標を新しい内容に当てない。旧版原文をディスクから復元できない場合は再取得を拒否する。
- 検証表の分母は登録した適用義務。未承認リンク、検証実行、承認は異なる。合成証跡は実行成功の根拠にしない。
- 比較画面は仕様の連続表示と、右側の成果物切替（RTL／検証パタン／SVA）を一つの左右二ペインにまとめる。右ペインの種別を切り替えても選択要求・仕様スクロールを維持し、URLに比較種別を記録する。パタンカードとcheckpointは選択状態を保持し、SVAへ移動後も「選択中パタン」で元のパタン・checkpointへ戻れる。履歴とURLにもこの選択を含める。ペイン比率はドラッグまたはキーボードで調整する。
- 仕様に直結した検証パタンは、追従モードを有効にしなくても右ペインに常時表示する。要求IDからパタンを引く逆引き索引をsnapshotごとに一度構築し、要求切替ごとの全レコード走査を避ける。windowed snapshotで新しいパタンを取り込んだ場合は同じ索引と表示キャッシュを更新する。カード描画は20件単位。

## データの流れ

1. model_loader.py が入力ルートと型、ID、参照、適用条件を検査する。変更されたsidecar JSONの読込・schema検査は、決定論的な結合順を保ちつつ4ワーカーで最大8件ずつ実行する。未変更レコードは前snapshotの値を再利用する。事前検証済みsidecarディレクトリ配下ではファイル名とleaf reparse pointを確認し、ファイルごとの重複した全パスresolveを避ける。source_index.py は未索引・変更済みファイルを既定4ワーカー（最大8）で読み、同時Futureをワーカー数の2倍までに制限する。初回 `/api/snapshot` は `202` と `INDEXJOB-*` を返し、UIはjobをpollして完了後にsnapshotを取得する。初回ロードとバックグラウンドsnapshot更新はキャンセルEventを持ち、UIの「索引をキャンセル」または `/api/v1/index/cancel` で停止要求する。走査中は最大1 MiB単位で協調停止し、offset SQLite transaction前にも取消を確認する。キャンセル・失敗時は新snapshotをpublishせず、最後のsnapshotを表示し続ける。CLIはCtrl+Cで停止する。1 MiBごとにSHA-256と256行ごとの物理バイト位置を作る。SQLiteには本文を格納しない。行・列からバイト位置への再利用キャッシュは8,192件のLRUにし、満杯時の一括破棄を避ける。Windowsの保存先はLOCALAPPDATA配下のsael/indices。完全な再計算はindex --full。`anchorKind=sv_ast` があるファイルはpyslang 11.0.0（MIT、Windows/Python 3.10 wheelあり）を一度解析し、AST locator/fingerprintの一意一致を確認する。8 MiBを超えるファイルはmodule/package/interface等の境界をストリーム走査し、各単位を別に解析する。1単位を超過/未対応とした場合はL1-partialまたはL0と診断する。行番号が変わった場合、実行時snapshotに再解決したspanを載せ、sidecar原文は変更しない。同じsnapshotの再ロードではパーサ索引を再利用する。
2. 版識別には設定、構成、原ファイルと sidecar の生バイトのハッシュを使用する。既存 DEMO-FIFO の照合では Git の LF と Windows の CRLF の差を許容する。更新の検知にはファイル識別子・サイズ・更新時刻を利用するため、属性を保持する外部変更では --full が必要。保存直前には原文も含めて再計算する。
3. ブラウザが表示中は約 6 秒ごとに更新状態を照会する。バックグラウンドで変更したレコードを再読込し、参照と審査状態を再評価する。作成中の版を画面に混ぜない。サーバーは現在と直前のモデルを保持する。選択操作は再索引を待たない。
4. graph.js が Web Worker で要求からリンク、ファイル内の範囲区間、範囲から要求への索引を構築する。アンカーを行ごとに展開せず、開始行で整列した区間木の最大終了行を使い、表示行と交差する範囲だけを探す。描画は範囲木でアンカーの有無だけを確認し、選択中アンカーだけを直接照合する。重複範囲を行ごとに全列挙しない。コード行のHTMLにはアンカーID全件を埋めず、クリック時も一致総数を数えながら64件だけを返して逆引きする。結果は100要求ずつ表示する。大規模snapshotは次のアンカーページを取得するたびに範囲木を走査するが、行数に比例した配列を保持しない。小規模snapshotのローカル逆引きと大規模API逆引きは結果を要求IDへ正規化し、候補一覧の描画契約を揃える。共有パターンの逆引きは 2 段階で行う。階層リンクは配列先頭削除をせず、カーソル式キューで巡回する。要求ジャンプ検索もWorkerへ送り、入力時の全要求走査をUIスレッドから外す。大規模カタログはID順なのでID前方一致を二分探索し、名称および途中一致はWorker内で走査する。サーバー側の要求ID一覧もソート済み配列で保持し、選択窓の位置は二分探索で得る。全要求に対するID→位置辞書を作らず、要求数に比例する重複ハッシュ索引を避ける。部分一致は16,384件ごとにWorkerのイベントループへ制御を戻し、入力が更新されたら旧走査を中止する。描画中の選択要求の実装影響は表示用参照数に重み付けしたLRU（合計16,000単位まで）でsnapshot内キャッシュし、切替・タブ再描画で同じリンク木を繰り返し集計しない。新しいリンク窓を取り込むとキャッシュを破棄する。影響集約はTraceを中間ID配列へ複製せず、アンカーごとに全件数・全件承認状態と表示用の先頭20例だけを保持するため、同一箇所への高ファンアウトでも一時オブジェクト数を抑える。関連RTL範囲は全件集計するが、リンク一覧は100件、検証パターンのカードは20件ずつ描画し、巨大なファンアウトでDOMを一括生成しない。同じ表示窓内で強調差分だけを更新する場合、選択アンカー集合は窓ごとに一度構築し、変更行間で共有する。全要求と全チェックポイントの直積を作らない。大規模snapshotの検証表は初回要求時にサーバー側でsnapshot単位に索引・要約を作り、summary と flag 判定は初回に集計する。行詳細と Trace/証跡の表示文字列は要求したページの最大100行だけで生成し、検索語がある場合にのみ詳細も検索対象にする。条件別の行番号をキャッシュし、検索、状態絞り込み、ページ位置、要求番号をクエリーで渡す。連続入力では前の fetch を中断し、遅れて届いた応答をチケットで捨てる。全Trace/Evidenceをブラウザーへ複製しない。
5. 要求 512 件以下は既存の一括ロードを使い、それを超える場合はID・タイトル・親IDだけの要求カタログを初回に読み、要求の説明、受入条件、アンカーなどは選択後の32件ウィンドウで取得する。起動時に表示用レコード配列を別途複製せず、ストリームから索引を構築する。さらに表示専用の `valid`、`execution`、`reviewState` 等が不要なレコード辞書はsnapshot内で共有し、表示時に加工する種類だけをコピーする。共有対象の元レコードは表示処理から変更しない。アンカー一覧は範囲座標に絞り、ハッシュや構文ロケータなどの詳細は必要なレビュー画面で取得する。コードは小さいファイルだけを初回応答に含める。上限は 1 件 64 KiB、192 行、合計 512 KiB。ほかは 192 行単位で取得し 8 区間までメモリに保持する。インライン本文は行数と文字長の定数時間判定で小サイズだけを分割し、サイズ判定目的で巨大文字列全体を走査しない。選択の連打はアニメーションフレーム内でまとめ、古いリクエストを取り消す。要求一覧は最大 48 件。同じコード区間では強調が変わった行だけを差し替える。HTTP応答はgzipを許容するクライアントに対して16 KiB以上を圧縮レベル1で転送し、展開後のAPIデータ構造は変えない。

## 計測の読み方と制約

- python tests/test_index_cache.py は 100 万行の一時ファイルで初回索引と別プロセスからの再利用を測る。再利用時間に Python 起動は含まない。
- python tests/index_files_scale.py は4本の100万行SV（合計96 MB）を4ワーカーで同時索引し、SQLiteからの温データ再利用も測る。project/索引モデル作成やブラウザー表示時間は含めない。
- python tests/core_load_scale.py はFIFO fixtureの一時コピーに4本の100万行RTLを加え、model_loaderの初回読込とprevious snapshot付き再読込を測る。LLM呼出し、SV AST/elaboration、ブラウザー起動時間は含めない。
- ブラウザ試験には Python Playwright と Edge が必要。python tests/viewer_speed.py は 1 万の合成要求、5 万の分散リンク、1要求への5千リンク集中、192行全体に重なる5,001アンカー、100万行の合成RTLを同じsnapshotに載せる。読み込み済みの A/B を30回選択してレイアウトを測定し、ランダムなRTL窓30回のp50/p95/max、重複範囲の64件ページ送り、未読込要求への100回連続選択で最後の要求だけを取得すること、別々のRTLページ応答を逆順に解放しても古い応答を適用しないことを確認する。大規模プロジェクト全体の初回索引、保存、さらに高いファンアウトまでは測らない。
- tests/viewer_smoke.py は既定fixtureを読み取り専用で配信し、最後にメモリ上のsnapshotから義務レコードを一時除去して不足表示を故障注入する。tests/viewer_large.py、tests/viewer_review.py、tests/viewer_task.py、tests/viewer_task_progress.py、tests/viewer_requirement.py、tests/viewer_impact.py は一時コピーを使用する。viewer_task.py はローカルadapterでRTL候補の計画・実行・レビュー、検証パタン候補の確認理由付きdraft保存、rationaleを伏せた独立反証、出典付き助言表示をブラウザーE2Eで確認する。viewer_task_progress.py は遅延した複数assignmentを使い、RTLの途中候補表示、未完了中の操作無効、完了後の有効化を確認する。viewer_index_cancel.py は初回非同期snapshotをUIからキャンセルし、snapshot未公開を確認する。viewer_requirement.py はspec選択、MODEL-B route、引用表示、人確認付き保存、resolved Anchorと未承認draftを確認する。viewer_impact.py はlocal adapterでsnapshot差分を計画・実行し、windowed snapshot上の未読込要求をhydrateした後、結果カードから左右比較へ移動して仕様原文・引用RTLを表示する。viewer_smoke.py は検証表から特定義務を選んで仕様原文と期待パタンを左右表示し、戻る/進むとURL再読込で選択checkpointを復元する操作も確認する。故障注入した未登録義務行については仕様原文・不足理由を左右表示し、gap状態の履歴とURL復元も確認する。
- tests/test_browse_http.py はブラウザーを起動せず、初期カタログ、要求hydrate、アンカー逆引き、検証表ページ、ソース行APIの同一snapshot往復をHTTPで確認する。
- tests/test_providers.py はRTL/検証パタン/仕様抽出/独立レビュー別の構造化JSON schema、store:false、環境キー未設定、HTTPS必須、origin外redirect拒否をHTTPモックで確認する。外部サービスへの実送信は行わない。tests/test_pattern_task.py はsnapshot固定taskの計画、検証義務付きcandidate、理由付き保存、未承認draft状態を確認する。tests/test_requirement_task.py はslice計画、引用のsource-bound検査、理由なし保存拒否、Requirement+Anchor draft保存を確認する。tests/test_conflict_review.py はrationaleを除外したレビュー入力、原文引用検査、助言結果の非永続を確認する。
- tests/matrix_scale.py は10,000要求、20,000義務、50,000リンクを作り、初回インデックス、ページ取得、検索、100行応答サイズを計測する任意の局所ベンチマーク。全テストの一部として自動実行しない。
- tests/reverse_scale.py は100,000件などの直接アンカー逆引きファンアウトを作り、初回ページとキャッシュ後ページを計測する任意の局所ベンチマーク。
- node tests/search_scale.mjs 1000000 はWorkerが使う要求検索関数の局所計測。ID前方一致とタイトル部分一致の応答を検査する。ブラウザーUIのレイテンシではない。
- 小規模プロジェクトは要求・リンクのメタデータを初回に読み、大規模プロジェクトは要求ページと選択範囲の関連メタデータを遅延取得する。コードページは読み飛ばしを含め要求範囲1 MiBまで。長い表示行や192行を超える範囲に制限がある。標準依存のSystemVerilog AST adapterは、ファイル全体をメモリに載せず8 MiB以下のトップレベル単位ごとに解析する。8 MiBを超える構文単位または物理行はL1未解析として診断し、後続のファイル全体を1つの巨大文字列に読み込まない。profile別elaboration、マクロ/include、UVMは未対応。task_router.py はロード済みCore snapshotから要求preamble付きRTL taskを組み立て、大容量コードのbounded byte-window参照、RTLの完全module優先分割、SHA-256検査、能力・データ区分に基づくAstra等への割当計画、注入adapter経由の応答検査と未保存draft Trace生成まで実装。仕様抽出はCoreからspecをbounded byte slicesに分割し、1 MiB超はAstraへ、sliceごと最大2 assignment並列で処理する。応答候補ごとの引用はsource snapshotの正確なbyte/line範囲と照合してからRequirement draft候補にする。Workbenchで仕様を選び、引用・statementを比較し、人が理由と確認を入力した場合だけRequirementとAnchorを原子的にdraft保存する。独立反証レビューはTraceの初期rationale/confidenceをプロンプトから除き、要求原文とリンク範囲のRTLを最大1 MiBまで別モデルへ渡す。応答findingsの引用座標と原文を検証し、結果はWorkbench内の助言表示に留め、Reviewレコードや承認へ変換しない。snapshotごとの増分再ロードでは再利用したresolved Anchorのspan mapも一緒に再利用し、Trace状態とViewer座標の不整合を防ぐ。検証パタン候補も要求・acceptance・検証義務と仕様source anchorを束縛し、schemaと義務参照を検査したdraft候補をWorkbenchから人が理由付きで保存できる。checkpoint Trace候補とsnapshot差分影響レビューも実装し、モデル引用をsnapshotに照合する。影響レビューは旧source本文を保持しないためhash差と現行bounded sourceだけを根拠にし、助言のみを返す。Workbenchは計画・実行・job結果取得APIとAI候補レビューを提供する。RTL jobは最大2 assignmentの境界で協調キャンセルし、validated候補と未処理範囲を保持した同一snapshot再開ができる。snapshot更新を検出すると旧jobをstaleとして扱い、新版での再計画を促す。RTL jobのtask、plan、検証済み結果、完了assignmentはユーザーキャッシュ（WindowsではLOCALAPPDATA）配下のSQLite checkpointへ保存し、再起動後は同一snapshotに限って残りを再開する。DB更新前にプロセスが終了したassignmentは再実行され得る。checkpointにはtask preambleと候補をローカル平文で保存する。RTLは1ジョブ内2 assignmentまで並列処理し、実行中provider呼出しは最大4（2 job×2）に制限する。進捗は完了したassignment単位で更新し、検査済み候補はjob完了前も `in_progress` データとして参照可能だが、Workbenchのレビュー・保存操作は完了後まで無効にする。候補はrange順に統合し、失敗範囲は未処理として残す。成果は人が確認してdraft保存する。`providers.py` にResponses API transportと環境変数認証を追加し、`provider-config.example.json` を使う設定宣言とCLIを提供する。キーのないproviderは実行不可、外部送信は既定OFF。全操作の履歴復元、Linuxの受入、AI-AT-01〜06全項目の受入は未完了。

## 2026-12-15 の局所計測

Windows、Python 3.10、ヘッドレス Edge。負荷試験を限定した開発時の参考値。各項目は別試験で、大規模 SoC で同時に成立する保証はない。

| 対象 | 結果 |
|---|---|
| 41,971,997 バイト、100 万行の CRLF 合成ファイル | 初回索引 1.3267 秒、別プロセスでの再利用 18.89 ms |
| 物理位置の配列 | 31,256 バイト。SQLite 全体やプロセスの使用量を含まない |
| 合成要求 1 万件、合成リンク 5 万件を追加した状態で FIFO の 2 要求を交互に 30 回選択 | 同期処理とレイアウトの中央値 5.0 ms、p95 5.9 ms、最大 13.4 ms |
| 既存リンク 1 件の変更 | 設定と変更した JSON のみ再読込。完全再構築と版・診断・有効リンクが一致 |

上記UI計測は旧区間展開方式での局所値。現在の区間木と選択集約のブラウザーE2Eは、実行環境に Python Playwright がないため未再実行。純粋な区間検索は10,000個の点アンカーと全ファイル範囲を含む照合で総当たり結果と一致した。

交換ボタンで仕様と RTL の場所を入れ替えられる。画面内の前後移動は最大 128 件。URL のフラグメントに要求・版・表示種別・明示選択したアンカー等を反映する。版が変わった場合は同じ要求 ID を探し、古い候補の自動表示を止める。ペイン比率はプロジェクト/profile別にブラウザーlocalStorageへ保存し、ドラッグ完了またはキーボード調整時に更新する。ブラウザー保存領域が使えない場合は既定幅で動作する。

画面内の前後移動では原文の版、先頭可視行、行の画面内オフセット、横スクロール位置を保持する。仮想表示の窓が変わっていても同じ版の行から復元する。同一タブの再読み込みでは座標を sessionStorage 経由で引き継ぐ。URLとsnapshotが一致する場合に限り復元する。共有URLにはスクロール位置を追加しない。限定ブラウザ試験は `python -B tests/browser_source_history_position.py`。

## 2026-12-16 の追加局所計測

Windows、Python 3.10、pyslang 11.0.0。人工コメントを含むファイルをトップレベル単位に分割して処理した試験で、ハードウェアの複雑さやメモリ最大量を示す値ではない。要求検索の行は同環境のNode.js v24.18.0で測った合成配列の処理時間。

| 対象 | 結果 |
|---|---|
| 8,999,897 バイトの合成SV、2 module、9 MiBのコメント部 | L1、5構文ノード、解析 537.1 ms |
| 100万行索引回帰 | 41,971,997 バイトを初回 1.084 秒、別プロセスのキャッシュ読込 21.95 ms |
| 128 KiBの行が続くファイルで11行を読み飛ばし | 指定した1行を正常取得。スキップ部分を表示ページの1 MiB上限に加算しない |
| 密なアンカー逆引き | `python tests/reverse_scale.py 100000`を3回。密なowner集合は初回・浅いページでは既存SetをID順に必要数だけ走査し、深いページ要求時に整列結果をキャッシュ。同環境の中央値で初回100件0.13 ms、浅いページ0.103 ms、深いページ34.59 ms、整列キャッシュ後0.029 ms、疎な1,000件0.75 ms |
| 密なRTLアンカー範囲 | `node tests/span_index_scale.mjs 100000`。10万個のランダムspanを対象に300行の全件一致と64件ページ順をbrute-force結果と照合。索引作成370.99 ms、行照会p50 0.0281 ms/p95 0.0529 ms。別の同一行へ10,000 spanを重ねたケースで64件ページを1.035 ms、総件数10,000件として取得。Node.js局所測定でブラウザー描画は含まない |
| 多ファイル初回索引のFuture上限 | `python tests/test_index_cache.py CacheTest.test_parallel_file_queue_is_bounded`。25ファイルを2ワーカーで索引し、待機Futureが4件以下、全ファイル完了を確認 |
| 4ファイル同時索引 | `python tests/index_files_scale.py`。各100万行、合計96,000,000バイトを4ワーカーで初回 1,942.9 ms、SQLite再利用 11.3 ms。4ファイルのoffset配列合計125,024バイト。model loaderやSV AST解析は含めない |
| Core cold/warm project load | `python tests/core_load_scale.py`。同期FIFO fixtureの一時コピーと4本の100万行RTL（96,000,000バイト）、7ソース。直近の初回model load 3,288.0 ms、同一入力のprevious snapshot付きload 226.5 ms、snapshot digest一致。初回内訳はsidecar収集のwall time 822.1 ms、並列workerのJSON読込時間合計1,450.6 ms/schema検査302.2 ms（収集時間と重複）、ソース索引1,900.8 ms。合成ファイルはASTアンカーを持たないためSV parse/elaboration性能値ではない |
| 100万件の要求カタログ（Node.js v24.18.0合成検索） | ID前方一致 0.74 ms、末尾1件だけに一致するタイトル検索 2,282.51 ms。タイトル検索はWorkerで16,384行ごとに制御を返し、新しい検索で中止できる。希少語は全件走査となり、完了まで時間がかかる |
| ブラウザー左右比較と操作 | Edge headlessで `python tests/viewer_smoke.py` を実行。連続原文表示、RTL／検証パタン／SVA切替、RTLペイン幅400px超、左右交換、履歴、SVA/CP選択の復元、RTL逆引き後の右スクロール不変を確認。ライト／ダークの操作画面を撮影し、二ペイン描画を目視確認 |
| 大容量コードの表示 | Edge headlessで `python tests/viewer_large.py` を実行。合成約100万行のRTLを192行窓で先頭・末尾付近から取得し、元ファイル更新後に旧hashの読込を409として拒否 |
| 統合ブラウザー性能（2026-12-16再計測） | Edge headlessで `python tests/viewer_speed.py` を実行。10,000要求、50,000分散リンク+1要求に集中した5,000リンク、100万行RTL、表示窓192行の全行に重なる5,001アンカー。選択要求の窓を含む初回payloadは非圧縮 2,630,912 B、gzip level 1で約79 KB。今回のwarm起動から初回選択可能状態1,446 ms、選択+レイアウト p50 18.3 ms/p95 18.4 ms/max 18.5 ms。RTL窓 p50 38.1 ms/p95 43.1 ms/max 45.5 ms（初回seek 162.26 ms）。5,001アンカーの64件ページ送りと、100回連続選択・旧応答破棄も通過。ブラウザー/OSの合成fixtureでの局所値で、設計規模全体の保証ではない |

AI向けコードsliceの生成では、moduleの前後にあるgapとmodule spanの一覧を配列化せず、疎なbyte範囲から遅延列挙する。各sliceの内容、digest、module境界の分割条件は維持する。`python tests/test_task_router.py -v`の26件で、完全module優先の分割、UTF-8境界、partial coverage、Astra向け分配、小taskのslice委譲、大文脈pattern taskのAstra専任を確認。slice数に比例する最終task metadataのメモリ量は別途計測していない。
| 100万行RTLの範囲表示 | 上記統合試験と同じ大規模snapshot。異なる位置の192行窓を30回取得。合成ローカル環境の参考値で、SoC設計全体の性能保証ではない |

右ペイン統合後にSmoke（仕様原文スクロールを保った右タブ切替、パタン／checkpoint選択、SVA往復、RTL逆引き後の右スクロール維持、履歴含む）、大容量表示、高ファンアウトのUI E2Eが通過。`python tests/viewer_layout.py` はEdge headlessで1280×720、1536×864（1920×1080画面を125%/150%表示したCSS viewportの代表寸法）、1920×1080、2560×1440を確認し、各ペイン360 CSS px以上、文書横はみ出しなし、仕様スクロールを維持したPattern/SVA/RTL切替を検査する。`python tests/viewer_keyboard.py` は仕様要求とRTLリンク範囲にbuttonロール・可視focusを確認し、Space/Enterで仕様→RTL→逆引きした要求→履歴戻りを通す。2026-12-16にはjumpKindの初期化順序不具合をviewer_speedで検出・修正し、統合性能試験を再通過した。viewer_impact.py はwindowed snapshot上の未読込要求を含むタスク結果ジャンプも確認する。高ファンアウトの連続選択と遅延応答破棄の結果は上表の局所値を参照。合成負荷の値はSoC実プロジェクトの保証ではなく、初回表示とDOM操作のみの測定である。

## 2026-12-16 の行列初期化プロファイル

`python tests/matrix_scale.py 10000 5` を同一環境で3回実行。合成snapshotは80,002レコード、要求10,000件、義務20,000件、リンク50,000件。Traceability matrix の詳細文字列を全20,000行に先行生成せず、初期ページの最大100行へ遅延した。行列インデックス構築は変更前の単発 2,027.7 ms に対し、変更後3回の中央値 1,072.1 ms。初回100行ページ生成は変更前 17.52 ms、変更後の中央値 6.65 ms。別途同一プロファイル試験で初回 BrowseIndex 構築は変更前 264.8 ms、変更後中央値 231.1 ms。変更前後のサンプル数が異なる局所比較であり、処理時間の保証ではない。詳細条件を含む検索は行ごとの詳細検査を要し、同3回の `term=fifo` 絞り込みは中央値 11.03 ms。

## SystemVerilog AST の補助索引プロファイル

`sv_adapter.py` のトークン索引はPython整数リストではなく64bit配列を使い、ASTノードのkind名と共有親スコープのqualified-name prefixを解析単位内でキャッシュする。pyslangを使った `tests/test_sv_adapter.py` は通過。3,000宣言・代入の合成モジュール（93,821 B、9,002 ASTノード）はcProfile累積3.534 sから2.617 s、`Index._build` は3.037 sから2.174 sになった。別の密RTL（487,821 B、45,002 ASTノード、L1）は同一プロセス3回の中央値で変更前8.28 s、変更後7.82 s。`tracemalloc` 実行時の変更後Python割当ピークは90.5 MiBで、親prefixキャッシュ導入前89.9 MiBに対し+0.6 MiB。Pyslangネイティブ割当は含まない。独立した1,000,000要素×2配列のメモリ比較はPython整数リスト69.5 MiB、64bit配列15.6 MiBで、SVパーサ全体の使用量ではない。Linux、大規模実SoC、Pyslangネイティブ部分の最大RSSは未計測。

大容量ソースの全体ASTノード上限に達した場合、以後の設計unitをparseし続けず停止する。正常に完了したunitの候補索引を`L1-partial`として返し、未処理分を診断に残す。上限直後までのモジュールだけが保持され、後続moduleを解析しないfixtureを追加し、`python tests/test_sv_adapter.py -v` の5件が通過した。これは対象RTLの後半を未解析にするため、`L1-partial`の結果を完全な候補集合として扱わない。

## RTL範囲の重なり描画

RTL 1行内の選択範囲を分割するとき、各分割片に全選択区間を再走査する方式をイベント累積に変更した。終端位置をソートした後は区間境界ごとに一定時間でマーク状態を更新する。1,000個の決定論的ランダム区間集合で旧分類と出力が一致。5,000個の重複区間を使ったNode.js単体計測は旧28.78 ms、新3.68 ms。行に選択範囲がない場合は区間Map/Set生成と分割を通らず、コードを一度だけ描画する。変更後の `python tests/viewer_speed.py` と `python tests/viewer_smoke.py` は通過。100万行RTLのランダム窓 p95 は直前計測43.6 msから36.5 msになったが、各1回の局所測定であり改善率の保証ではない。Node計測はHTML生成・EdgeのDOM/layoutを含まない。

## Windowed Worker のメモリ寿命

大規模snapshotでは、graph Workerが初期カタログから画面用のリンク・span索引を作ってMainへstructured cloneした直後に、Worker側のrecords配列とbuild専用Mapを解放する。以後Workerに残すのは要求検索用カタログとsnapshot識別情報で、検証表ページはサーバーAPIへ要求する。Main側の索引と画面動作には影響しない設計。`python tests/viewer_speed.py` はwindow hydration、100回連続選択、100万行RTL窓を通過。2026-12-16の再実行ではウォームサーバーから初回選択可能まで1,427 ms、選択+layout p50/p95/max 18.3/18.4/18.4 ms、RTL窓 p50/p95/max 30.0/35.3/36.1 ms、初回seek 147.71 ms。要求1件へ5,000本の実装Traceを集中させたfixtureを含む。測定ごとの局所値であり保証ではない。初期structured clone中の一時ピークとブラウザーのheap最大値、Worker解放前後のメモリ差は未計測。検索後のWorker検索カタログ保持はコード経路上で確認したが、このE2Eでは検索操作自体を測っていない。

## 描画・リンク引当ての選択ホットパス

RTL表示窓の行描画では、少数（24以下）の選択anchorを直接照合し、それより多い場合は選択対象だけの一時`SpanIndex`を構築する。全source anchorやglobalの高密度overlapを列挙せず、非選択アンカーが多数同じ行に重なるファイルの無関係な走査・一時配列生成を避ける。既表示窓のハイライト更新は旧/新選択範囲の対称差行だけを置換し、維持される範囲内のDOM行を再利用する。 選択イベントはstateとnavigation tokenを更新し、次の`requestAnimationFrame`で最後の状態だけを描画する。同期の即時描画と次frame描画が重複していた経路を1回にまとめる。windowedデータ取得後の再描画、履歴復元、matrix選択も同じschedulerを使い、旧応答をtokenで破棄する。差分行の判定も少数は直接照合、多数は変更anchorだけの一時indexで行う。リンクのowner+relation別`outgoing`索引と親子要求索引は既存構造を利用し、同じTrace索引を画面専用Mapとして重複保持しない。

`python tests/viewer_speed.py` の10,000要求・50,000分散Trace・5,000高ファンアウトTrace・5,001重複アンカーfixtureを再実行。初回選択可能までの時間は同日2回のウォーム起動で1,162/1,475 ms、選択+layout p50/p95/maxは18.3/22.0/22.3 msと18.3/20.8/20.9 ms、100万行RTL窓30回はp50/p95/max 21.4/27.3/29.2 msと29.1/39.2/45.7 ms。両試行で5,001アンカーのページング、100回の連続選択と旧応答破棄を確認。`python tests/viewer_smoke.py`も完走。これは単発のローカル参考値で、メモリピークや実SoC保証ではない。

差分描画の対称差区間更新を含む3回目の同試験は初回選択可能1,307 ms、選択+layout p50/p95/max 21.7/24.1/24.5 ms、100万行窓 p50/p95/max 39.3/51.3/53.6 ms（初回seek 155.39 ms）。試行間の差があるため、ここから性能改善率は主張しない。viewport確認 `python tests/viewer_layout.py` も通過。

Trace索引の重複保持を除いた現行コードでの再実行は、初回選択可能1,533 ms、選択+layout p50/p95/max 18.8/20.4/21.5 ms、100万行窓 p50/p95/max 29.1/33.9/35.5 ms（初回seek 136.47 ms）。5,001件の重複アンカー、100回選択後の旧応答破棄に加え、現行コードで `viewer_smoke.py`、`viewer_keyboard.py`、`viewer_layout.py` を再実行した。環境のばらつきと非圧縮の測定を含むローカル合成試験。

選択対象だけの描画indexを含む再実行は初回選択可能1,895 ms、選択+layout p50/p95/max 18.5/20.6/21.9 ms、100万行窓 p50/p95/max 39.4/44.1/47.1 ms（初回seek 189.25 ms）。このfixtureでは5,001アンカーが192行に重なるが、当該要求で選択する実装アンカーはその一部。5,001アンカーの逆引きページングはglobal indexを使い総件数を保持する。性能値は前回よりばらついており、描画indexの速度改善は主張しない。目的は未選択overlapを全列挙する一時コストを抑えること。3つのUI E2Eと `git diff --check` は通過。

24 anchor以下の直接照合と選択subset indexの閾値分岐を含む現行コードは、初回選択可能774 ms、選択+layout p50/p95/max 18.4/20.5/20.8 ms、100万行窓 p50/p95/max 35.4/45.1/55.3 ms（初回seek 194.65 ms）。fixtureでは少数選択と5,001件global overlapを併用。ページングと連続選択を再確認。初回起動・ランダムseekの単発値には大きな環境変動がある。

## 検証リンクの再描画キャッシュ

観測Traceをpattern/checkpoint単位で再走査していた処理を、pattern ID→checkpoint field ID→anchor IDの二段索引に変えた。Trace参照配列をoutgoing indexに重ねて保持せず、Worker初期化時に一度グループ化する。SVA範囲のキャッシュは参照数合計16,000まで、要求からパタンへの一覧キャッシュも参照数合計16,000かつ256要求まで。windowed snapshotへ追加TraceまたはPatternを取り込んだ際は双方を破棄して正しさを保つ。`python tests/viewer_smoke.py` でパタン、checkpoint、SVA間の移動と選択復元を確認。合成100,000観測Traceを100 checkpointへ振り分けたNode.js局所計測では、checkpointごとの旧filter 738.77 ms、新しいグループ化+100 lookup 79.23 msで件数一致。ブラウザーDOM/layoutを含まず、実設計の保証ではない。

逆引き索引（anchor/pattern ID→要求ID）はWorker構築時から`Set`へ格納し、複数Traceが同じ要求を参照しても要求IDを重複保持しない。windowed hydrationで追加されるownerも同じSetに加える。逆引き利用側はSetを反復し、SVAからパタンへの復元は`has`で判定する。変更後の`python tests/viewer_smoke.py`と`python tests/viewer_speed.py`は通過。後者の合成大規模snapshotでは全体payload 10,672,420 Bに対しカタログ+初回windowは2,630,912 B（gzip level 1で約79 KB）、選択+layout p95 18.4 ms、100万行RTL窓p95 43.1 msだった。重複ownerの件数を異なるID数まで削る設計だが、Set自体のheap削減量はブラウザー計測していない。

## WorkerからMainへの索引転送

Workerは画面側で参照されない`anchorsByFile`と`destinations`（Artifact/VerificationPatternの別リスト）を作り、レコード本体とともにstructured cloneしていた。両索引の作成と転送を削除し、既存のレコード本体・span索引・Trace索引を維持する。AnchorとArtifact情報はレコード本体に残るため表示機能への影響はない。変更後の`python tests/viewer_smoke.py`、`python tests/viewer_speed.py`、`git diff --check`が通過。structured cloneのバイト数やheap差はブラウザー計測していない。



描画scheduler化後に `python tests/viewer_speed.py` を再実行。Edge headlessで10,000要求・50,000分散Trace・5,000高ファンアウトTrace・100万行RTL・5,001重複anchorのfixtureを使用。初回選択可能2,640 ms、選択+layout p50/p95/max 25.6/26.1/27.1 ms、RTL窓30回 p50/p95/max 39.8/44.7/52.7 ms（初回seek 202.14 ms）。同一JavaScript task内の100選択ではstatus DOMのcommitが1回で、最後の選択Aが反映された。別途100回連続選択後の旧応答破棄、5,001 anchorのページ送りも成功。同期即時描画を無くした際の選択レイテンシであり、旧試験と測定条件が異なるため性能改善率を主張しない。


impact cacheが返すRTL active-range配列をWeakMap keyにし、source artifactごとの絞り込み配列と選択anchor `SpanIndex`を再利用するようにした。snapshot windowの追加リンクでimpact cacheが無効になれば新しい配列となり、古いindexはWeakMapから回収可能になる。Edge headlessで同一の大規模fixtureを再実行し、選択+layout p50/p95/max 25.6/26.1/26.1 ms、100万行窓 p50/p95/max 33.8/42.9/43.9 ms（初回seek 208.76 ms）。同一task内100選択の単一commit、windowed 100回burst、stale応答破棄、重複anchor pagingが通過した。比較条件が異なり前回比の改善率は主張しない。キーボード移動と履歴戻りも再通過。

Astra provider設定例の `maxInputBytes` を850,000へ変更し、GPT-6.3 Astraの公式922,000 input-token上限より余白を取った。`ResponsesAdapter` はinstructions、JSON化したtask context、structured-output schemaのUTF-8論理入力サイズを送信前に計算し、provider設定上限を超えた場合はHTTP要求を行わず失敗させる。ルータはbatchごとに65,536 bytesをenvelope reserveとして確保する。これはtokenizer実測ではなく保守的なbyte上限であり、プロバイダーや入力形式の変更時は再調整が必要。

## 追加windowと高ファンアウトのキャッシュ

追加Traceの所有要求、祖先、割当を継承する子孫を無効化対象とする。無関係な要求の実装リンク集計は再利用する。通常の重み付きLRUを超える結果は直近1件のみ別枠で保持する。観測リンクのキャッシュは追加時に破棄する。大規模Edge試験では100万行窓のp95 44.3 ms、100連続選択の単一commitと旧応答破棄を確認した。局所合成データの測定値。

## RTL階層図

選択要求に割り当てられたComponentの照合結果から、明示されたトップとインスタンス経路を表示する。定義のみのComponentは単独で表示し、未解決経路は接続線を作らない。最大40要素、経路深さ8まで表示し、省略件数を示す。要素を選択すると対応RTLへ移動する。周辺階層は登録RTLの構文索引から必要なモジュールだけを取得し、子を50件ずつ展開する。接続式とparameter上書きを表示する。generate条件や階層ごとのparameter値は展開せず、信号単位のネット配線は未対応。`python tests/viewer_interface.py` でトップと子の接続線、要素選択、端子差異表示を確認した。

## 信号接続の表示

周辺階層の名前付きポートで信号識別子や定数のビット・範囲選択を選ぶと、同一モジュール内で範囲が重なる接続先を図と一覧で表示する。定数幅の +: と -: にも対応する。全幅と部分選択の比較では幅が未確定のため破線にする。方向やドライバは推定しない。信号と定数の連結は入れ子8段、信号64個まで分解し、各要素の接続先を表示する。連結後のビット位置は計算しない。変数による選択、一般式、連結の反復、位置指定、generateの条件評価は対象外。接続先は50件ずつ取得し、信号索引を直近8モジュールまで保持する。モジュール境界を一度索引化し、以後の選択解析は記録したbyte範囲を読む。単一モジュールの構文解析は直近16件まで保持する。

## 大量アンカーの遅延取得

アンカーが20,000件を超える snapshot では初期カタログからアンカーを除く。原文窓の紐付け行は `source-map`、クリック時のアンカー一覧は `anchor-page`、詳細は `anchor` から取得する。行の索引は統合済み区間を二分探索する。アンカー一覧は開始行と終了行の索引で総件数を求め、部分木の最小・最大終了行で該当しない区間や取得済み区間を飛ばす。深い混在区間では探索量が増える場合がある。原文窓の行情報は画面側で直近16窓まで保持する。

`tests/test_lazy_anchors.py` は乱数固定の区間とページを全件照合する。`python tests/viewer_compact_impact.py --lazy` は2万件超のアンカーで原文移動と一覧のページ送りを確認する。

## 大きな要求階層の集約

要求ウィンドウの子孫展開が256件を超える場合、選択要求の詳細とサーバー側の実装集約を返す。子孫ごとの Trace をブラウザーへ一括転送しない。集約はアンカー別の件数、承認状態、先頭20件の参照と Component 割当を保持する。祖先からの割当も集計する。集約結果は snapshot 内で直近2件を保持し、画面側も選択・固定中を優先して保持する。

リンク一覧は100件ずつ `/api/browse/{snapshot}/impact/{requirement}?start=100` から取得する。ページ移動時は描画範囲と Component を再転送しない。描画用の範囲は artifact ごとに重複を統合し、終了行索引から表示窓に重なる範囲だけを `impact-ranges` で取得する。画面側は直近8窓を保持する。同一行内に多数の非重複範囲がある場合、その行の応答量は増える。選択要求自身の Trace と検証パタンの詳細は引き続き要求ウィンドウに含まれる。

`tests/test_compact_impact.py` と `tests/viewer_compact_impact.py` で子孫 Trace の非転送、件数、継承割当、画面の追従表示を確認した。

## 重複範囲の描画とページ取得

リンク一覧の区間索引は開始位置順の木に加え、終了行のソート配列と部分木の最小終了行を保持する。表示行の総件数は開始済み件数から終了済み件数を引いて求め、全要素が該当する部分木はページ取得時にまとめて飛ばす。混在した部分木では要素をたどるため、任意分布で一定時間を保証しない。

選択中のハイライトは重複する文字範囲を統合してから索引化する。リンク一覧は元のアンカーを保持する。差分行の判定には存在照会を用い、重複アンカーを行ごとに列挙しない。同じ Component 配列を再表示する際は端子表の DOM を再構築しない。区間照合と統合は `tests/span_index_scale.mjs` と `tests/highlight_index.mjs`、画面は `tests/viewer_speed.py` で確認できる。

追加ウィンドウによるキャッシュ無効化では、共有する祖先を集合へ一度だけ追加する。同じファイル内の表示範囲が変わらない場合は原文取得と描画を省略する。要求の原文アンカー配列と紐付け結果を再利用し、無関係なウィンドウの取得でリンク一覧を再構築しない。明示的な行移動では省略しない。キーボード移動と関連要求の画面試験を通過した。

## 原文検索

左右ペインの検索ボタンまたは Ctrl+F で、現在の原文ファイル全体を検索する。検索は大文字小文字を区別する文字列一致で、最大128文字。サーバーは1回につき最大1,048,576 Unicode文字を走査し、最大50件を返す。続きは行・列カーソルで取得する。長い行の続きではbyte位置を再利用する。結果から該当行・列へ移動し、一致範囲を強調する。検索を閉じると取得を中止する。

`tests/test_source_search.py` と `tests/viewer_source_search.py` はUnicode、チャンク境界、結果からの移動を確認する。

## Markdown仕様表示

仕様ペインは見出し、両端にパイプのある表、インラインコード、太字を整形する。行番号と原文のUnicode位置を使ってハイライトを維持する。「Markdown 原文」で原文表示に切り替えられる。HTMLはエスケープする。コードフェンス内は整形を抑え、窓をまたぐ場合は原文の疎なチェックポイントから状態を復元する。画像、一般的なMarkdownの全構文、複数行の表は未対応。

`node tests/markdown_line.mjs` と `python tests/viewer_markdown.py` で表、原文切替、テーマ変更を確認する。

## 長い原文行

通常の192行窓が1 MiBを超える場合や長い行を含む場合は、各行の先頭を最大4096 UTF-8 bytesまで取得する。省略行の「列を開く」から4096 Unicode文字ずつ移動できる。列表示は選択中の範囲を色付けする。大規模な要求では列窓に重なる範囲だけをサーバーから取得する。初回の遠い列への移動には行頭からの走査が必要で、続きの移動では直近128個のbyte位置を再利用する。アンカー座標のbyte変換も長い行を分割走査する。

描画用の単一行範囲は開始列索引で先頭4096列までに絞る。残りの原文は列表示から参照できる。複数行範囲は行の重なりを維持する。50,000個の離れた列範囲の索引と、長いUTF-8行の画面移動を重点試験した。

リンクから省略列へ移動した際は「列を開く」が対象列を指す。列表示では選択範囲を列窓との交差で取得し、Unicode文字位置で色付けする。遠い列のリンクからの復元と色付けは `tests/viewer_compact_impact.py --long-line --lazy` で確認した。

`tests/test_source_columns.py` は長いUTF-8行、CRLF、列位置を確認する。`python tests/viewer_compact_impact.py --long-line --lazy` は省略行と列移動を画面で確認する。

## Git原文の版比較

「版を比較」で登録原文とGitコミットを選択する。Git blobをユーザーキャッシュ内の一時領域へ索引化し、最大2件、各2 GiBまで保持する。Gitの行差分を区間として保持し、表示行から旧版と現行の行番号を引く。差分区間は直近4組を保持する。初回はGitの差分計算と原文索引が必要。100,000を超える変更区間、1 MiBを超えるGit差分行、2 MiBを超える表示窓はエラーにする。画面と単体試験で変更行、210行挿入後のページ間対応を確認した。

## 仕様原文からの関連付け

仕様ペインで原文を選択して関連付けレビューを開くと、原文の行・列を表示する。現在の要求に登録済みの仕様アンカー内であれば、関連先RTLと範囲を指定して草案をプレビューできる。登録範囲外では関連する行から要求を選択する。整形表示と原文表示の両方で操作できる。仕様アンカー自体の新規登録はこの操作では行わない。

`python tests/viewer_spec_selection.py` で両表示からの草案プレビューを確認する。

## レビュー選択の索引

要求ごとの検証パタン、成果物ごとのアンカー、種別ごとの関連先をブラウザ内で索引化する。レビューを開く際に全レコードを走査しない。関連先は最大100件ずつ表示し、ID・名称検索では1000件ごとに処理を譲り、古い検索を中止する。遅延読込時の既存アンカー選択は取得済みの範囲に限る。未取得の範囲は行・列を直接入力できる。

`node tests/record_store.mjs` は10万アンカーで追加・置換・削除後の索引を確認する。

## レビュー原文プレビューの取得

原文範囲は成果物のハッシュとUnicode行・列を指定して取得する。1範囲は192行以内かつ64 KiB以下。サーバーは必要なbyte範囲のみ返す。画面は最大4件を並行取得し、同一範囲を共有する。レビューの切替時に進行中の取得を中止する。長い行の遠い列は初回に行頭からの走査を要する。

`python tests/test_source_range.py`、`node tests/range_reader.mjs`、`python tests/viewer_review.py` で範囲、並行数、レビュー操作を確認する。

## 仕様からの手動要求登録

仕様本文を選択して「選択を要求化」を押す。ID、要求文、分類、適用条件、必要な受入条件と理由を入力し、内容確認後に未承認草案として保存する。原文のハッシュと座標を検証し、要求とアンカーを sidecar にまとめて保存する。版競合時は新版で確認し直す。

既存ソースを登録するときは `init --spec spec.md --rtl gate.sv --no-requirements` で要求を空のまま開始できる。最初の要求は仕様ファイルと行・列を指定して登録する。要求登録後に通常の左右比較を使用できる。

`python tests/viewer_manual_requirement.py` と `python tests/viewer_first_requirement.py` は一時プロジェクトで保存と再読込を確認する。

## SVの単位境界と宣言

大容量ファイルのモジュール名照会は走査中のファイル位置を保存・復元する。単独行の timescale、default_nettype（wire/none）、resetall、celldefine、endcelldefine はバイト位置を維持して構文解析対象から除外する。これらの意味を elaboration に反映しない。include、マクロ、条件コンパイルは引き続き未対応として診断する。

`python tests/test_sv_unit_stream.py` で8 MiB超の複数モジュール、宣言付きの位置保持、include拒否を確認する。

## 大容量SVアンカーの選択解析

8 MiB超のRTLではモジュール境界を一度索引化し、ASTアンカーのシンボル先頭に対応する一意のモジュールだけを解析する。重複モジュール名は曖昧として拒否する。直近4モジュールのASTを再利用し、同じ原文ハッシュの増分更新でも境界索引を再利用する。モジュール名を特定できない構文は従来の全体解析へ戻る。単一モジュールの8 MiB・ノード上限は継続する。

`python tests/test_sv_unit_stream.py` は全体ノード予算を超える構成で後方モジュールのアンカー解決と重複名拒否を確認する。

## 長行のアンカー検証

原文ハッシュ照合、SVアンカー候補の結合、AI候補の引用照合は文字範囲取得を共用する。長い物理行でも短い範囲を検証できる。検証対象は最大192行・1 MiB。位置の特定には遠い列までの走査が必要な場合がある。

長行の列チェックポイントは原文表示・検索・アンカー検証で共有する。直近128位置を保持し、同じ行の直前位置から走査を再開する。並行要求ではキャッシュ操作のみをロックし、原文走査は並行実行する。永続索引から復元したSourceにも同じキャッシュを初期化する。

## レビュー署名の計算

共有要求・アンカーの正規JSONを最大4096件・8 MiBまで再利用する。Trace署名は従来と同じ正規JSON配列を逐次ハッシュする。モデルのレコードは読取専用として扱う。編集は新しいレコードとsnapshotを作成する。

`python tests/test_digest_cache.py` はFIFOの全Traceで従来の署名との一致とキャッシュ上限を確認する。

## 大容量RTLのAI割当準備

8 MiB超のRTLは全体ASTを構築せず、字句走査で得たモジュール境界を使用する。小モジュールと間のテキストを入力上限内でまとめ、大きな単位はUTF-8境界で分割する。境界走査できない場合は固定byte窓に切り替える。全範囲のbyteハッシュと連続性を維持する。境界索引は同一snapshotで再利用する。大容量タスクのAstra指定と外部送信許可条件はルーターが引き続き検査する。

`python tests/test_large_rtl_routing.py` は8 MiB超・1000モジュールで全体ASTが呼ばれないこと、全byteの被覆、Astra不在時の未処理状態を確認する。

## ブラウザ性能測定

`SAEL_BENCHMARK_REPORT` に出力先を指定して `python tests/viewer_speed.py` を実行すると、ウォーム画面起動・選択とレイアウト・RTL窓移動を各30回測定する。生成するJSONにはp50/p95/maxと環境を記録する。試験用の合成10k要求・50kリンク・100万RTL行を使用し、サーバー索引構築時間は起動時間に含まない。

Windows測定結果は [viewer benchmark](benchmarks/viewer-windows-2026-12-16.json) に保存した。ウォーム起動p95 1410 ms、選択p95 45 ms、RTL窓移動p95 51 ms。ローカルEdgeでの結果で、Linux、実プロジェクト、ハードウェア要件全体の検証は別途必要。

## 初回索引中の仕様閲覧

初回索引中は「仕様を先に読む」から許可された仕様ルート内のMarkdownを読取専用で閲覧できる。64 KiB単位でUTF-8境界を保ち、ファイルの更新時刻・サイズ等が変わった場合は再度開く。要求・リンクの編集は索引完了後に利用できる。一覧は200件まで表示し、相対パスの直接指定にも対応する。

`python tests/test_source_preview.py` と `python tests/viewer_index_preview.py` で範囲制限、版変更、パス拒否、索引待機中の画面を確認する。

原文の行プレビューは同一 Source 版の窓を共有し、同時要求の重複読み取りをまとめる。キャッシュは最大64窓、行文字列等の推定サイズ8 MiBまでの LRU とし、再利用時もファイル版を検査する。返却するリストは要求ごとに複製する。`python -B -m unittest discover -s tests -p test_source_preview_cache.py` で並行取得、版変更、上限、失敗後の再試行を確認する。

## 比較ファイルの固定タブ

右ペインの「＋ ファイル」から RTL、テスト、SVA、checker、coverage を固定タブとして開く。同一 snapshot・profile・成果物のタブは再利用する。要求の選択を変えても固定タブを保持し、「追従表示」で通常の関連表示へ戻る。タブ切替時は表示行と横スクロール位置を保持する。固定状態は画面セッション内で保持する。

ファイル検索は名前と ID を照合し、結果の DOM は最大 100 件に制限する。本文は既存の行窓取得を使用する。`python tests/viewer_artifact_tabs.py` で固定、切替、追従復帰を確認する。

ペインの最大化と縮小は元の幅比率を保持する。左右交換、最大化、固定タブの選択は画面履歴に含める。ブラウザ試験に `SAEL_UI_EVIDENCE` を指定すると、操作後のライト・ダーク画面を指定ディレクトリに保存する。

AT-007 の連続操作は `python tests/viewer_selection_burst.py` で確認する。隔離した FIFO の RTL を延長し、実際の行取得に遅延を入れて 100 回選択する。最終要求と仕様の強調を確認し、遅延経路が実行されたことも検査する。

## HDL プロファイル索引

階層照合の HDL パス表とモジュール名表はモデル内でプロファイルごとに一度構築し、複数の要求で共有する。同一パスの成果物が複数ある場合は曖昧として診断する。新しい snapshot は新しいモデルで索引を構築する。専用試験は `python -m unittest discover -s tests -p test_semiconductor_model.py`。

RTL 提案の分割結果と範囲ハッシュは同じ索引済み Source、成果物、分割サイズで再利用する。キャッシュは最大32件かつ65,536範囲に制限し、再利用時もファイルの版を検査する。変更済みファイルは再索引が必要。試験は `python -m unittest discover -s tests -p test_large_rtl_routing.py`。

左ペインでも「＋ ファイル」から仕様原文を固定できる。左右の固定タブは独立して切り替え、画面履歴で選択を復元する。仕様タブは現在の snapshot 内の登録済み文書を対象とする。

左ペインでは RTL、テスト、SVA も固定できる。左に RTL、右に SVA を開いて比較できる。

## ソースの連続スクロール

行窓の端に近づくと次の窓を先読みし、端では96行ずつ重なる窓へ移動する。表示中の行と画面内の位置を保持し、DOM は最大192行のままとする。先読みは同時3件、本文キャッシュは8窓まで。長行のプレビューと版検査は通常の取得経路を使用する。 `python tests/viewer_source_scroll.py` で往復を確認できる。

## 手動リンクの RTL 構文照合

8 MiB を超える HDL では選択範囲を含む一意のモジュールを探し、そのモジュールだけを構文解析する。範囲検索用の表と最大4件の構文索引を再利用する。一意に特定できない場合は範囲アンカーを保持する。関連試験は `python -m unittest discover -s tests -p test_reviews.py`。

## 書き込み前の版検査

承認・提案保存の直前に原文と sidecar の内容を再ハッシュする。内容が一致したレコードは解析済みオブジェクトを再利用し、HDL 構文索引はハッシュとファイル版が一致する場合に再利用する。同サイズ・同時刻の変更も検出する。原文全体の読み取り時間は残る。 `python -m unittest discover -s tests -p test_verified_load.py` で全量読み込みとの一致を確認する。

原文ハッシュとファイル版が一致した場合、疎な行オフセット索引も再利用する。内容が変わった原文は索引を再構築する。

変更影響レビューのプロバイダー実行は、同時投入する Future を最大2件に制限する。多数の割当を一括投入しない。試験は `python -m unittest discover -s tests -p test_bounded_assignments.py`。

固定タブは再読込時にセッション内で復元する。タブを開くと原文をストリームでコピーし、ハッシュを照合してローカルキャッシュに保存する。snapshot が変わったタブでは保存済みの旧原文を閲覧・検索でき、明示操作で現行版を開ける。保存に失敗した場合は再試行できる。保存前に原文が変わった場合、旧版は閲覧できない。キャッシュはプロジェクトごとの索引ディレクトリの `pinned-sources` に置き、ディスク上の旧原文は自動削除しない。機密性と容量を考慮して管理する。試験は `python tests/viewer_tab_versions.py`。

RTL 提案は空いた実行枠に次の割当を投入する。同時呼び出しは2件、順序確定待ちを含む投入済み割当は最大4件。結果は範囲順に保存する。速度測定には実プロバイダーが必要。

原文検索は1回の走査を最大1 Mi文字に区切り、同時走査を4件に制限する。混雑時は HTTP 429 を返し、画面は短い待機を挟んで最大5回試行する。検索の中止や画面を閉じる操作で待機を解除する。

1万行の原文を固定タブで開く性能は `python tests/viewer_open_speed.py --report <出力先>` で30回測定する。各回は新しいブラウザコンテキストを使用する。OSのファイルキャッシュは温まっている可能性がある。計測には選択から最初の行描画までを含め、索引構築は含めない。

要求窓の実装リンクが1024件を超える場合、実装リンクの全レコードを画面へ送らず、選択要求の集約結果を返す。紐付け一覧は100件ずつ取得し、描画範囲は原文窓ごとに取得する。同一要求への同時集約と描画範囲索引の構築は共有する。試験は `python -m unittest discover -s tests -p test_compact_impact.py`。

検証パタンの紐付けが多い要求は20件ずつ表示する。ページは snapshot 内のID順で固定し、パタンID指定で対応ページに移動できる。要求全体のSVA追従では対応範囲の索引をサーバーで集約し、表示中の原文窓だけ取得する。パタンやcheckpointを選択した場合はその範囲に絞る。ブラウザ試験は `python tests/viewer_pattern_pages.py`。

## 巨大な行を含む原文へのジャンプ

256行ごとの行頭位置に加え、ファイル途中の1 MiB境界ごとに行番号、Unicode列番号、バイト位置を24バイトで記録する。UTF-8文字やCRLFの途中に境界がある場合はその直前に位置を合わせる。表示、プレビュー、検索の再開、リンク原文の取得、AI候補用の抜粋でこの索引を共有する。これにより、長い行の末尾や直後に移動するときに行頭から読み直す必要がなくなる。表示ページ自体の上限は192行かつ1 MiBのまま。通常のSQLite索引と固定タブの旧版索引は、追加情報が必要なファイルについて初回に再構築する。回帰試験は `python tests/test_source_checkpoints.py`。

2026-12-16にWindows、Python 3.10.9で `python tests/long_line_scale.py` を実行した。日本語と絵文字を含む合成コメント1行とその次のRTL行からなる32,000,017バイトのファイルで、索引データは728バイト。索引作成後に各操作を30回測定した。HTTP、ブラウザー描画、初回索引時間は含まない。

| 操作 | p50 | p95 | 最大 |
|---|---:|---:|---:|
| 長いコメント直後のRTL行の取得 | 3.547 ms | 4.215 ms | 9.638 ms |
| コメント後半のランダムな3文字の範囲取得 | 6.895 ms | 15.465 ms | 17.930 ms |

## 連動線の描画

連動線はスクロールと変更通知を animation frame ごとにまとめる。SVG の線と点は再利用し、座標が変わった場合だけ更新する。関連行の DOM 一覧は行の追加・削除、選択状態、表示状態の変更時に再取得する。表示範囲外の行は二分探索で飛ばす。切替と左右交換の回帰試験は `python tests/viewer_link_overlay.py --compact`。

## 検証表の紐付け索引

受入条件ごとに義務とトレースを索引化する。要求全体に適用されるリンクと条件固有のリンクを取り出し、他の条件の根拠を混在させない。検証パタンへのリンクは ID と checkpoint の組で照合する。回帰試験は `python tests/test_matrix_index.py`。

検証表の検索結果はスナップショット内で最大4条件、合計200万行分まで再利用する。検索語を延長した場合は前の一致行から絞り込む。同一検索の同時実行は共有する。異なる検索の走査は最大2件とし、混雑時は HTTP 429 を返す。入力は150 msまとめる。旧リクエストを中止すると、検索 ID を指定して `POST /api/v1/matrix/cancel` に通知する。サーバーは128行ごとに中止を確認する。通知が検索開始より先に届いた場合も中止を記録する。429 の場合は中止可能な待機を挟み最大5回試行する。索引と画面の回帰試験は `python tests/test_matrix_index.py` と `python tests/viewer_matrix_coverage.py`。

初回の検証表索引構築も中止を確認する。中止した構築結果は公開せず、次の要求が再構築する。構築ロック待ちの要求も中止できる。

## 画面アセットの再利用

同梱の HTML、CSS、JavaScript はファイル版ごとにメモリ上で再利用し、16 KiB 以上の gzip も事前生成する。ETag と no-cache でブラウザーの再検証を行い、変更がなければ 304 を返す。プロジェクト API は no-store を維持する。試験は `python tests/test_static_assets.py`。

## 狭幅表示

900 CSS px 以下では関連バーを初期状態で折り畳み、仕様と比較対象を切り替えて表示する。選択、固定タブ、履歴は保持する。関連追従を開始すると比較対象へ移動する。広幅に戻ると両ペインを表示し、関連バーの保存設定を復元する。試験は `python tests/viewer_narrow.py`。
## 検証表の検索と描画

検索時に展開する紐付け詳細は、スナップショット内で検索用テキストとして再利用する。
キャッシュは最大65,536行かつ8 Mi文字に制限し、65,536文字を超える行は保存せず検索する。
検証表のページは20行ずつ描画し、次のフレームの間に入力処理を許す。
検索やページ切替で古くなった描画は中止する。
フレーム分割の制御は `node tests/frame_batch.mjs` で確認できる。

## 大規模タスクの割当照合

タスクの内容ハッシュと範囲集合は不変タスクごとに一度計算する。
割当計画は入力ダイジェストで候補を絞り、割当全体の一致も確認する。
各割当の実行・結果検証では全範囲の集合や全割当の走査を繰り返さない。
範囲の本文ハッシュと外部送信許可は実行時にも検査する。
同一RTL・分割条件の初回解析が並行した場合は、一つの解析結果を待ち合わせる。
失敗時は待機側にもエラーを返し、次の要求で再試行できる。
RTLチェックポイントの形式2では範囲をタスク側に一度格納し、割当側は範囲番号を参照する。
形式1も復元できる。範囲番号の型と境界を復元時に検査する。

RTL計画APIの `summaryOnly: true` は最初の50割当と全体件数を返す。
送信先と実行可否は全割当から集計する。詳細はセッション認証付きの
`GET /api/v1/tasks/rtl/plans/{taskId}?snapshot={id}&start=0&size=50`
で取得できる。 `assignment` に割当番号を追加すると、その範囲一覧を取得する。
ページサイズは100以下とする。既定の計画APIは従来の全項目を返す。

RTLジョブの進捗取得に `compact=1` を指定すると、残り範囲一覧を展開せず件数を返す。
実行中のチェックポイントには途中候補と完了割当番号を保存し、残り範囲は計画から必要時に復元する。
従来の取得では実行中の残り範囲一覧も返す。
SQLiteでは不変の計画を `rtl_job_plans` に一度保存し、進捗更新は `rtl_jobs` のみを書き換える。
旧形式の計画は復元でき、次の保存時に分離する。両方を合わせた保存上限は16 MiBとする。

計画と保存の単独測定は `python tests/rtl_plan_scale.py --ranges 10000 --updates 10` を使う。
合成範囲を使用し、providerは呼び出さない。測定対象は計画生成、ページ生成、初回保存、進捗保存、復元。

## 一括レコード形式とMVP契約

docs/19 はMVPの正本を1ファイル1レコードとする。docs/12 の一括形式は後続仕様に属する。
ローダーは既定で一括形式を拒否する。Python APIの `load(..., allow_bundles=True)`
で後続拡張を有効化できる。MVP準拠の入力確認には
`python tests/check_mvp_contracts.py` のFIFO fixture検査を併用する。
CLIとWorkbenchは既定の単一レコード契約を使用する。

仕様原文中の単独行の Markdown 画像参照は、登録済み SVG 図面に限り回路図ビューで開ける。相対パスは仕様ファイル基準で解決する。外部 URL、ルート外、未登録ファイルは取得しない。原文の座標を保持する。一般画像のインライン描画は未対応。検査は node tests/markdown_line.mjs。

Markdown の強調範囲は Unicode 座標で整列・統合し、各表示断片は二分探索から必要な範囲だけを走査する。50,000 個の重複範囲と Unicode の回帰検査は node tests/markdown_line.mjs。

比較ペインの既定幅は区切り線を除く領域の仕様45%・比較55%。各ペインを360px以上に制限し、区切り線のダブルクリックで等分する。交換後も保存する値は仕様ペインの比率とする。幅変更時は表示可能範囲へ補正する。幾何と操作の回帰検査は node tests/split_layout.mjs。

右ペインの比較対象で仕様を選択できる。左右の固定ファイル一覧は仕様、RTL、テスト、UVM、SVA、checker、coverageを含む。左右のファイルは独立して固定できる。仕様×仕様とRTL×仕様では右側もMarkdown原文座標を保持して表示する。

左の「検証パタン」で要求に属するパタンを表示し、右に SVA またはテストコードを開く。checkpoint 選択時は固定ファイルに属する観測リンクだけを強調する。FIFOシミュレーション生成先のスコアボードリンクは draft/imported として保持する。

固定ファイル選択は graph Worker の共有カタログを検索する。4096件ごとに制御を返して旧検索を中止し、画面には先頭100 IDと総件数だけを返す。入力延長では最大20万件の一致位置を左右それぞれ再利用する。検査は node tests/file_search.mjs。
### Astra タスク識別子の省メモリ生成

RTL 語彙検索と範囲 digest は、入力が原文順なら既存の範囲列を再利用する。
順序が異なる入力は安定ソートする。検索用の開始 byte は 64 bit 配列で保持する。
`test_source_ordered_ranges_reuse_input_and_preserve_digest` は列の再利用と
並べ替え後の digest 一致を確認する。実モデルの推論時間は測定対象外。

Windows / Python 3.10.9 の合成10,000範囲の単回測定では、構築済み圧縮索引のチェックポイント検索準備は追加1,096 bytes、全位置辞書の生成は589,260 bytesだった。500候補の並べ替えは全範囲走査12.81 ms、索引利用4.00 msだった。索引構築費用は別途必要。再測定は `python tests/rtl_plan_scale.py --ranges 10000 --updates 10` を使用する。実モデルの通信時間は含まない。

チェックポイントの範囲番号は、密な範囲IDの場合にタスクの圧縮位置索引を再利用する。範囲ごとのPython辞書を追加作成せず、参照内容の一致を検査する。疎なIDは従来の辞書を使用する。`test_checkpoint_slice_positions.py` で並べ替えと不一致を検査する。

`TaskRequest.digest` と割当の入力ハッシュは、範囲ごとの正規 JSON を順に SHA-256 へ投入する。全範囲の辞書配列と巨大な JSON バッファの同時確保を避ける。構造化コンテキストのハッシュはタスク内で再利用する。識別子の形式は従来と同一で、`python tests/test_streamed_task_digest.py` が従来形式との一致を検査する。
### 比較ペインの原文検索

右ペインの仕様・RTL・テストは表示中の原文を検索し、SVA は SVA ペインを検索する。対象ファイルが未登録の場合は検索対象なしと表示する。前のペインに残ったファイルを検索対象にしない。検証パタン表示では原文検索を無効化する。
### 検証原文の種別

SVA 表示では `observed_by` のうち SVA 成果物の範囲だけを索引から取得する。テスト表示では選択チェックポイントのテスト成果物を優先する。比較欄の SVA 件数も同じ種別で集計する。無指定の検証索引は従来どおり全種別を返す。
### 外部モデルの転送制御

Responses transport は HTTP リダイレクトを追跡しない。接続先が転送を返した場合は最終 HTTPS URL の設定を要求し、認証ヘッダーとソース本文の転送を防ぐ。`test_provider_redirect.py` でリダイレクト拒否を確認する。
### Astra 入力予算と JSON エスケープ

Core が作る source slice は UTF-8 テキストの JSON 化後の byte 数を保持する。割当では範囲メタデータも加算し、引用符やバックスラッシュの多い RTL で入力上限を超えるバッチを避ける。通信直前の実サイズ検査は引き続き実施する。旧 checkpoint などサイズ情報のない範囲は従来の byte 数を使用する。`test_wire_budget.py` はエスケープの多い入力の分割を検査する。
### RTL 入力予算の実測

`python tests/rtl_wire_scale.py --mib 16 --slice-kib 128` は引用符とバックスラッシュを含む生成 RTL を索引化し、割当の JSON サイズと範囲ハッシュを検査する。Windows / Python 3.10.9 の単回測定では約 16 MiB に対し 256 KiB 範囲で 32 割当、128 KiB で 26 割当、96 KiB で 25 割当だった。実モジュール境界、要求文脈、応答時間により結果は変わるため、既定の分割幅は維持する。外部 API の応答時間は測定に含まない。
### クイック検索と関連移動

Ctrl+P はファイル・要求・検証パタンを検索する。検索は Worker で実行し、古い入力の結果を破棄する。F8 / Shift+F8 は RTL 関連範囲を順次移動し、必要に応じて次ページを取得する。右ペインで SVA またはテストコードを選択すると、同じキーで要求に紐づく検証範囲を移動する。Alt+左右は比較履歴を移動する。パタン選択時は関連要求を開く。

### 要求抽出と独立レビューの割当実行

空いた worker に次の割当を補充する。先行範囲が遅い場合の先行投入と応答の保持は worker 数の2倍の範囲に制限する。結果は入力順に統合し、途中結果の全範囲列挙は原則250ms以上の間隔で更新する。割当失敗は未処理として残す。検査は `test_ordered_assignment_batches.py`、`test_requirement_task.py`、`test_conflict_review.py` を使用する。

### 原文窓の DOM 再利用

スクロールで原文窓が移動した際、同じ版・選択・表示設定で重なる行の DOM を再利用する。原文、行のマップ、長行の切詰め、コードフェンスの状態が異なる行は再描画する。新規行は連続区間ごとに描画し、スクロール位置を維持する。境界の検査は `node tests/source_window.mjs` を使用する。5,000行の合成RTLで内蔵ブラウザの窓更新を確認した。描画時間の改善率は未計測。

### 関連線の更新

関連線の端点キャッシュはペイン単位で無効化する。構文強調用の要素やテキストの変更では端点一覧を再収集せず、表示位置の再計算を予約する。非表示の端点は一覧から除外する。判定の検査は `node tests/link_overlay_mutations.mjs` を使用する。

### 原文検索ページの再利用

Source ごとに検索語と開始位置をキーとする最大32ページを保持する。再利用時もファイル版を検査し、長行の再開用バイト位置を復元する。検索語の編集時は旧リクエストを中止し、結果とページ履歴を消去する。検索中の空ページでは到達行を表示する。検査は `python -m unittest discover -s tests -p test_source_search.py` を使用する。

### 関連アンカーの照合

要求の実装リンクを集約した際のアンカーID辞書を、関連理由の取得と所属確認にも使用する。選択のたびに対象一覧を走査しない。検査は `test_impact_reasons.py` と `test_compact_impact.py` を使用する。

密な逆引きのページ送りでは、保持中の直前ページのカタログ位置から走査を再開する。異なるアンカー集合の位置は共有しない。検査は `test_reverse_pages.py` を使用する。

### RTL の定義移動

RTL の識別子を Ctrl+クリックすると、同一モジュール内の一意なポート、信号、parameter 宣言へ移動する。構文木で識別子を確認し、局所宣言による隠蔽や重複、未対応のプリプロセッサ入力では移動を停止する。階層名、関数、パッケージを横断する定義解決は未対応。モジュール境界と直近4モジュールの構文検索結果を版付き原文ごとに再利用する。8 MiBを超えるモジュールは対象外。検査は `test_sv_definition.py` を使用する。

### ワークナビゲータ

仕様、RTL 階層、ファイル、検証、ブックマークを切り替える。Worker がコンパクトな一覧を保持し、画面には最大60件ずつ渡す。仕様ツリーは親を折りたためる。現在の要求への移動時には必要な親を展開し、該当ページを表示する。検索は折りたたみ状態に関係なく一致を表示する。ブックマークは ID のみをブラウザ内に保存する。

検査には `node tests/navigator_search.mjs` を使用する。実ブラウザで同期 FIFO の仕様選択、階層移動、ブックマーク操作を確認した。

大規模モードでは Component の RTL モジュール名と成果物 ID を初期一覧に保持する。詳細なパラメータは一覧に含めない。検査は `python -m unittest discover -s tests -p test_component_catalog.py` を使用する。520件の追加 Component を含む一時 FIFO で階層取得を確認した。テーマ別の画面証跡は `.sael-cache/ui-evidence/navigator/` に保存した。

### RTL 自動追従

自動追従は承認済みトレースの有効な RTL アンカーを優先する。直接リンクを優先し、同順位ではパス、行、列、ID の順で決定する。承認済みの対象がない場合、候補プレビューが有効なら未承認候補を明示して表示する。無効ならコード位置を維持する。候補は関連一覧からも選択できる。大規模モードの選択先は Core が要求ごとの関連索引を初回構築するときに算出する。検査は `test_follow_anchor.py` を使用する。

自動追従の描画には承認済みトレースの範囲だけを使用する。同じアンカーに承認と候補が混在するときは承認リンクが存在する範囲として表示する。大規模モードでは `impact-ranges?approved=1` で承認範囲を取得する。

候補表示を明示的に有効化した場合は `impact-ranges?proposed=1` で候補範囲を表示窓単位に取得する。承認範囲と候補範囲の指定は排他的とする。候補の表示は承認状態を変更しない。

関連線は `impact-edges/{requirement}` に artifact、first、last、state を指定して取得する。表示行に交差する直接リンクの原文アンカーを返し、承認と候補を分離する。線は一度に最大8本を描画する。

仕様ペインの表示窓は sourceArtifact、sourceFirst、sourceLast をまとめて指定する。両ペインの可視範囲に交差するアンカーを選び、仕様側のスクロールでも関連線を更新する。

SVA とテストコードの自動追従にも承認済みトレースを使用する。SVA の一覧取得は全候補と承認済み範囲を区別する。範囲取得時の `approved=1` は承認済み範囲の索引を参照する。候補の明示選択は引き続き可能。

検索ダイアログを閉じるか検索語を編集すると、ブラウザは GET を中止し、検索 ID を使って Core にも中断を通知する。Core は最大 64 Ki 文字単位の読み取り時に中断を確認する。中断済みの ID が先に届いた場合も検索を開始しない。検索結果のキャッシュには完了したページだけを保存する。検索枠が埋まっている場合は 429 を返し、画面は上限付きで再試行する。

### 関連マップの描画

カードの位置は描画フレームごとに一度だけ読み取り、全端点の位置を取得した後に SVG を更新する。サイズと経路が変わらない場合は属性更新を省略し、既存のパス要素を再利用する。検査は `node tests/relation_map_render.mjs` を使用する。

### RTL 階層プレビューの上限

階層プレビューは最大40ノードを表示し、入力 Component の走査も最大320件に制限する。上限後の未処理件数を表示する。全 Component の取得はナビゲータを使用する。10万件の合成カタログに対する読み取り件数を `node tests/topology_scale.mjs` で検査する。

### 原文のキーボード移動

原文窓の関連行はペインごとに Tab 停止位置を一つにまとめる。上下キーで表示窓内の関連行を移動し、Home / End で先頭・末尾へ移動する。Enter / Space で関連要求を開く。別の窓へは行移動操作を使う。検査は `node tests/mapped_keyboard.mjs` を使用する。

### レビュー依存範囲

レビューのダイジェストに要求の原文アンカー、検証義務の要求、パタンの要求・義務を含める。Trace は端点とその依存範囲を照合する。依存アンカーが未解決なら承認を失効させる。従来のダイジェストで保存されたレビューは依存範囲の追加により再確認が必要になる場合がある。原文ハッシュ不一致の範囲アンカーは保守的に未解決とする。試験は `test_digest_cache.py` と `test_reviews.py` の該当ケースを使用する。

### Core 基準測定と範囲検証

Windows 10 / Python 3.10.9 の合成 10,000 要求、50,000 Trace、1,000,001 RTL 行を測定した。最適化前の初回読込は 395.8 秒、差分読込は 11.9 秒、BrowseIndex 構築は 21.5 秒だった。詳細は [測定結果](benchmarks/core-baseline-2026-12-17.json) を参照。ブラウザ描画と HTTP は含まない。

プロファイルを受け、範囲アンカー検証は成果物ごとにハンドルを共有し、最大 8 MiB の行ブロックを保持する。処理開始・終了時に版を検査する。複数行や大きいブロックは通常の範囲読取に戻す。任意のレコードバンドル拡張では 128 件単位のスキーマ検証を最大4プロセスで実行する。プロセス障害時は通常検証へ戻す。縮小構成 500 要求の変更後読込は単回 9.03 秒だった。基準規模での変更後測定は未実施。

標準の個別レコードも、128件以上の読取バッチではスキーマ検証を別プロセスへ分配する。最大512ファイル、合計8 MiB を目安に処理し、検証後にファイル版を再確認する。失敗診断は元のファイルへ戻す。プロセス起動が失敗した場合は通常検証へ戻す。Windows の通常ファイルでは、安全性確認に使った lstat の版情報を再利用する。500要求・6,003個別レコードの単回読込は最終のファイル確認最適化前に46.8秒だった。最終変更後の基準規模性能は未測定。

1,000要求、5,000 Trace、100,001 RTL 行の任意バンドル構成を30回の操作計測で確認した。[結果](benchmarks/core-1000-bundled-2026-12-17.json)の初回は約14秒、差分読込は約0.61秒だった。表示索引構築は約2.13秒だった。標準個別ファイル構成、HTTP、ブラウザ描画はこの結果に含まない。

LF のみの原文は生バイトのハッシュを正規化ハッシュとして共有する。CR を初めて検出した位置で共通のハッシュ状態を複製し、以降は CRLF 正規化用に別計算する。境界をまたぐ CRLF と空ファイルは `test_index_cache.py` で検査する。

初回索引が失敗またはキャンセルされた場合も「仕様を先に読む」を表示する。原文プレビューは索引に依存しない。仕様一覧の応答が遅れても手入力したパスを上書きしない。索引成功時にプレビューを閉じ、通常の比較画面へ移行する。

### 差分スナップショットのハッシュ

公開済みの不変レコードを同じオブジェクトとして再利用できた場合、前版のレコードハッシュを使う。新規・再読込レコードは内容から再計算する。スナップショット ID の計算形式は変えない。検査は `test_digest_cache.py` で同一結果と再計算対象を確認する。

### 範囲索引ワーカー

ペインごとに完了済みワーカーを保持し、次の範囲索引作成で再利用する。処理中の選択が置き換わった場合はワーカーを終了して中断する。ページ離脱時に待機中・処理中のワーカーを解放する。検査は `node tests/highlight_jobs.mjs` を使用する。

### 索引公開と進捗

関連データ、原文、整合性検査、表示索引の段階を索引ジョブに記録する。原文件数と関連データ読取件数は取得可能な範囲で表示する。表示索引の構築中もキャンセルを確認し、公開直前にファイル版を再確認する。旧版の API ビュー初期化は書込ロックから独立させる。検査は `test_publication.py` を使用する。

### ブラウザの表示索引構築

初期レコード索引は非公開の状態で短い処理単位に分け、描画へ制御を返す。完成後に比較画面へ渡す。100,000件のアンカーと重複 ID の動作は `node tests/record_store.mjs` で確認する。同期 FIFO の表示証跡は `.sael-cache/ui-evidence/catalog/` に保存した。大規模ブラウザ描画の実測は別途必要となる。

### 描画時間の計測

URL に `?metrics=1` を付けると、フッターの「描画計測」で選択から仕様・RTL 表示までの時間と明示リンク移動の時間を確認できる。描画通知は DOM 更新後の2フレームを含む。最大1,000件を保持し、中央値・p95・最大値を表示する。

内蔵ブラウザの同期 FIFO、1280×720、DPR 1 で関連移動を反復した。最適化後の選択から RTL は29件、p95 134.6 ms、明示リンクから RTL は30件、p95 114.2 ms だった。操作の重複で取り消された描画は計測に含まれない。初回表示は約1.63秒だった。単一の初回計測から p95 は判定できない。10k要求の基準データと指定画面サイズでの判定は未実施。

### 大規模ブラウザ計測

合成10,000要求、50,000 Trace、約100万RTL行のバンドル構成を内蔵ブラウザの1280×720、DPR 1で測定した。明示リンクから実際のRTL強調表示までの30回のウォーム操作は p95 132 ms、選択から仕様表示までは p95 211.4 ms だった。合成リンクは未承認のため、自動追従の選択からRTL表示までの時間は未測定。初回表示の単回観測は約1.8秒、索引構築は約132秒だった。1920×1080での受入判定は未実施。計測では強調表示のない再描画をRTL移動に数えない。

表示窓は画面高に合わせて行数を制限し、同一版・範囲・表示設定の直近4窓の DOM をペインごとに再利用する。合成データは `python tests/generate_scale_project.py .sael-cache/scale-p0-bundled --requirements 10000 --rtl-lines 1000000 --bundle-size 500` で生成し、`python tests/scale_workbench_server.py .sael-cache/scale-p0-bundled --port 8795` で読み取り専用の計測サーバーを起動する。ブラウザでは `?metrics=1` を指定する。通常の個別ファイル構成の性能はこの結果から判定できない。

要求カタログには最初の解決済み仕様アンカーの位置を含める。要求選択時は関連情報の取得と並行して仕様を読み、取得後に全範囲で更新する。解決済みアンカーがない場合は先読みしない。`test_source_preview_catalog.py` でカタログの選別を検査した。520要求の合成データで内蔵ブラウザの要求切替と原文の一致を確認した。1万要求での変更後の改善率は未測定。

描画の予約をマイクロタスクでまとめ、イベント処理後に次のフレームを待たずに読込を開始する。合成1万要求の内蔵ブラウザ計測では、ウォーム要求切替30回の仕様表示が p50 105.2 ms、p95 133 ms、最大146.5 ms だった。要求切替直後に明示リンクを押す操作は30回でRTL表示 p50 114.3 ms、p95 231.2 ms、最大276.8 ms だった。両操作を重ねた測定であり、単独リンク計測との直接比較はできない。自動追従と1920×1080での判定は未実施。

[計測値](benchmarks/browser-scale-preview-2026-12-17.json) の初回表示は索引公開後の単回観測で、1.5秒目標のp95判定には不足する。

RTL候補表示時は先頭2つまでの異なる原文窓を先読みする。先読みは同時3件までとし、操作時には進行中の同一版の読込を共有する。長行や失敗した読込はキャッシュしない。`node tests/source_row_loader.mjs` で共有、上限、失敗後の再試行を検査した。520要求の内蔵ブラウザで要求切替後のRTL信号の一致を確認した。

先読み導入時の1万要求計測では、要求切替後にリンクを押す30回のRTL表示は p50 100.6 ms、p95 267.4 ms、最大316.8 ms だった。前回の p95 231.2 ms を上回り、改善は確認できなかった。計測時は追従を有効にすると先読みが停止していた。承認済み追従先がない場合も候補の先読みを許可するよう修正した。修正後の基準規模は再測定が必要。

### ペイン位置の一括計測

左右の移動先を同一フレームで計測し、全位置の読取後にスクロールを更新する。位置固定中は中央寄せを省略する。古い読込の移動要求は破棄する。`node tests/pane_center_queue.mjs` と内蔵ブラウザで遠方行、固定、リンク移動を確認した。

1万要求で同じ連続操作を30回行った結果、仕様表示 p95 122.7 ms、RTL表示 p95 265.4 ms、最大299.1 ms だった。RTLの150 ms目標は未達。直近の原文窓を保持する際は、行マップも再取得せずに再利用する。この追加変更後の性能は未測定。

### レビュー情報の遅延計算

大規模索引ではレビュー状態と承認可否を構築時に保持し、対象ダイジェストは要求ウィンドウやパタンページの応答時に計算する。応答形式は従来と同じで、索引内のレコードは変更しない。承認時は引き続きサーバーで対象版を検証する。

合成1,000要求・5,000 Traceの単回測定で表示索引構築は約411 msだった。従来の記録は約2,130 ms。別実行の比較であり、基準1万要求での改善率は未確定。`test_compact_review_display.py` で計算の遅延と応答一致を検査した。

ブラウザの要求ウィンドウとパタンページは `compact=1` でダイジェストを省略する。レビュー画面は選択した対象の詳細を版固定APIから取得する。既定のAPI応答は従来どおりダイジェストを含む。`test_compact_windows_defer_review_digests` で省略時の計算回数と対象別取得を確認した。内蔵ブラウザでレビュー詳細の表示を確認した。

検証パタンのレビュー履歴は要求ウィンドウとパタンページの両方に含める。`test_pattern_review_window.py` で履歴の取得を検査する。

変更後の合成1万要求を内蔵ブラウザで測定した。1280×720、DPR 1で要求切替後の明示リンク移動30回はRTL p50 114 ms、p95 310.2 ms、最大320.7 msだった。仕様表示 p95 は129.5 ms。自動追従は合成リンクが未承認のため未測定。RTL目標は未達。計測モードでは原文、行マップ、対応範囲、Markdown文脈の待ち時間も個別に記録する。

RTL候補の先読み時は、遅延アンカー索引の行マップも同時に取得する。同一窓の移動は進行中の行マップ取得を共有する。先読みの同時実行は3件までとする。この追加変更の基準規模の性能は未測定。

3,500要求・21,000アンカーの合成データで遅延索引を使用し、内蔵ブラウザの仕様とRTLの強調一致を確認した。単回の明示リンク表示は158.5 msだった。受入用p95を示す測定ではない。

### 合成承認リンクによる自動追従の測定

`tests/add_scale_reviews.py` は合成ベンチマーク専用のレビュー記録を生成する。レビューの対象版・解決状態・スキーマを検証し、合成記録であることを理由とレビュー担当名に記録する。人による承認や検証実行の証跡には使用しない。既存レビューのあるプロジェクトは拒否する。

生成した合成プロジェクトの複製に `python tests/add_scale_reviews.py <複製先> --count 32` を実行し、読み取り専用の計測サーバーで開く。追従を有効にし、異なる30要求を順に選択して、対応するRTL強調を照合した。[測定結果](benchmarks/browser-approved-scale-2026-12-17.json)では1万要求・5万Trace・100万RTL行、1280×720、DPR 1で自動追従 p95 119 ms、30/30一致だった。初回表示は単回約1.72秒で、1.5秒のp95受入は未確認。承認リンクは32件の合成データで、実SoCの性能や独立レビューを証明しない。

### 原文とメタデータの並列取得

原文窓の開始行、表示行数、成果物の行数から取得範囲を決め、原文読取と行マップ、対応範囲、Markdown文脈の取得を同時に開始する。原文取得が失敗した場合は関連リクエストも中断する。520要求の内蔵ブラウザで要求切替後の仕様とRTL強調の一致を確認した。基準規模の時間は変更後未測定。

### 初期表示の処理分離

ナビゲータの階層構築は初回のナビゲータ要求までワーカーで遅延する。ウィンドウ化された索引では全Traceのクライアント索引を構築しない。新規の既定画面では仕様とRTLの原文窓をUI初期化と並行取得し、通常の取得処理で共有する。取得に失敗した場合は通常経路で再試行する。ブックマークからの起動は従来の選択経路を使う。

ナビゲータの単体試験と3,500要求の内蔵ブラウザで比較画面およびナビゲータを確認した。初回表示の1万要求におけるp95は未測定。

### 公開済み索引の転送

スナップショットのJSONが16 KiB以上の場合、公開時にgzip表現を一度作成して版とともにメモリに保持する。ブラウザごとの取得では圧縮済みデータを再利用する。非圧縮要求には元のJSONを返す。API応答は引き続き `no-store` とし、圧縮データを外部やディスクに保存しない。対象版を最大2版保持するため、圧縮データ分のメモリが追加される。

`python -m unittest discover -s tests -p test_browse_http.py -k test_snapshot_reuses_private_compressed_payload` で再圧縮なしの応答、展開後の一致、非圧縮応答を確認した。初回索引時間とメモリの増分は基準規模で未測定。

### 既存索引からの起動測定

合成基準プロジェクトの索引を公開したサーバーを起動したまま、内蔵ブラウザで30回再読込した。1280×720、DPR 1。仕様の初回描画は p50 765.0 ms、p95 1158.7 ms、最大1160.2 ms。RTLは p50 818.0 ms、p95 1158.7 ms、最大1180.1 msだった。[測定値](benchmarks/browser-startup-scale-2026-12-17.json)に各回の値を記録した。

計測はナビゲーション開始からペイン描画通知までを対象とする。初回索引時間は含まず、ブラウザキャッシュは温まる可能性がある。操作可能性全体、指定ハードウェア条件、別ブラウザでの受入判定は追加確認が必要。

計測モードに `interactiveMs` を追加した。同一要求の関連情報取得後に左右ペインが描画され、2フレーム経過した時点を記録する。原文プレビューだけでは完了としない。基準規模の公開済み索引で内蔵ブラウザを30回再読込した結果は p50 953.8 ms、p95 1124.7 ms、最大1187.5 msだった。[操作可能表示の測定値](benchmarks/browser-interactive-scale-2026-12-17.json)を参照。これは左右描画の代理指標であり、キーボード操作や全機能の準備完了までを保証しない。

### 要求検索の段階的な絞り込み

検索ワーカーは、100件未満で全件走査を終えた部分一致結果の位置を保持する。次の検索語が直前の語を含む前方拡張なら、その位置だけを再走査する。100件で打ち切った結果とID前方一致は再利用しない。新しい検索が届いた場合は旧走査の結果を破棄する。`node tests/requirement_search_cache.mjs` で結果同一性、打切り、取消、再走査数を確認した。内蔵ブラウザでも名称の絞り込みと要求選択を確認した。基準規模での検索p95は未測定。

### RTLジョブの永続化間隔

途中候補と進捗は各バッチでメモリに反映する。SQLiteへの途中保存は前回から8割当完了、または1秒経過した後のバッチ境界で行う。終了、キャンセル、版競合時は引き続き即時保存する。異常終了では保存前の完了割当、順序待ち、実行中の割当が再実行され得る。外部プロバイダー呼出しが重複する可能性があるため、再開時の費用に注意する。閾値試験とキャンセル・再開試験を個別実行した。実プロバイダーでの書込削減率は未測定。

複数RTLの計画では、同じファイルが別の順序で選択されても、版と分割幅が一致すれば原文分割を再利用する。割当の範囲IDは各タスクの順序に合わせて再生成し、byte範囲とdigestは維持する。順序を入れ替えた2タスクで分割が各ファイル1回となることを個別試験した。

### 検証パタン候補の義務被覆

選択要求の義務を一度索引化し、既存パタンは選択要求に関係するものだけを入力する。生成後は保持した候補のcheckpoint参照から被覆義務を集計し、未被覆IDを返す。未被覆や候補上限による打切りがあれば `incomplete_search` とする。被覆は候補の参照状況を示し、検証実行や承認を意味しない。

義務は最大50件ごとの独立コンテキストに分割する。各割当を個別検証し、最大2割当を並列処理して元の順序で統合する。総コンテキストのbyte上限は引き続き適用する。75義務の試験で50件と25件への分割、割当分離、未被覆集計を確認した。

75義務の個別試験と既存パタン保存試験を実行した。隔離FIFOとローカル模擬providerで、未被覆2件の表示を内蔵ブラウザの両テーマで確認した。証跡は `.sael-cache/ui-evidence/pattern-coverage/` に保存した。

総コンテキストのbyte上限に達した場合は、収まる割当だけを計画し、`nextBatchStart` を返す。次ページは同じsnapshotと要求集合で `batchStart` を指定して計画する。画面では現在の候補を確認した後に次の範囲を明示的に計画できる。各ページの被覆はそのページに限られる。単独の割当が上限を超える場合は計画を拒否する。75義務の個別試験でページ間の範囲連続性を確認した。

### 密な列範囲の描画

転送用の結合済み範囲は開始位置と終了位置が単調に並ぶ。列表示では終了位置を二分探索し、表示末尾を越えた時点で走査を終了する。5万の非連続範囲を持つ1行で、末尾付近の取得結果と配列アクセス回数の上限を個別試験した。

変更影響レビューの計画では変更レコードIDを集合化し、複数の経路で検出したTraceをIDで統合する。大量のTraceに対して変更レコード集合を再構築しない。

大規模RTLのAST解析では、設計単位ごとに同じファイルを開き直さず、走査ストリームの位置を復元して再利用する。100単位の個別試験でファイルオープン1回と解析結果を確認した。実ストレージ上の速度改善率は未測定。

### 全体原文検索

`Ctrl+Shift+F` は登録済みの仕様・RTL・検証ソースを版固定APIで検索する。最大3ファイルを先読みし、結果はファイル順に表示する。次ページでは未検索範囲から再開し、取消時は進行中の検索を停止する。原文全体をブラウザへ転送しない。検索は大文字小文字を区別する。個別試験と内蔵ブラウザでファイル間移動、仕様原文へのジャンプ、両テーマを確認した。証跡は `.sael-cache/ui-evidence/global-search/` に保存した。

検証コードの検索結果はテストコード種別で開き、要求選択が変わるまで該当ファイルと範囲を維持する。隔離した検証ソースで追従操作後の強調を内蔵ブラウザで確認した。証跡は `.sael-cache/ui-evidence/test-source-jump/` に保存した。

ソース表示の列範囲判定はUnicodeコードポイント数を使う。日本語・絵文字・CRLFを含む隔離仕様で、検索結果の列と強調文字列を内蔵ブラウザで確認した。証跡は `.sael-cache/ui-evidence/unicode-crlf/` に保存した。ドラッグ選択全体のAT-021受入判定には追加確認が必要。

RTL計画の分割メタデータはプロジェクト専用のローカル索引領域に `rtl-partitions-v1.sqlite` として保持する。内容hash、サイズ、成果物ID、分割幅、形式版をキーにし、チェックサムと連続byte範囲を検査して再利用する。原文本文は保存しない。破損や索引領域の利用失敗時は再計算する。実行時には引き続き原文範囲のdigestを照合する。新しいSourceインスタンスでの再利用と破損時の再計算を個別試験した。

`python tests/benchmark_rtl_partitions.py` は隔離した生成RTLで初回と永続索引再利用の計画時間を測る。2026-12-17のWindows環境で9,001,890 bytes、3,000 module、70範囲を各1回測定した。通常行の字句走査を省略する前は初回16.96秒、変更後は3.50秒、永続索引再利用は0.010秒だった。Source索引構築は別計測で変更後0.189秒と0.155秒。ファイル構成とI/Oに依存する単発値であり、p95や実SoC性能を示さない。境界の一致は別途1,000単位の生成入力で旧走査と照合した。

`--comments` では行末コメントを含む入力を生成する。14,761,890 bytes、3,000 module、114範囲の単発測定で、初回20.59秒から3.98秒に短縮した。永続索引再利用は0.012秒。文字列、属性、ブロックコメント、プリプロセッサを含む行は従来の字句走査へ渡す。混在入力1,000単位の境界を旧走査と照合した。

Git差分生成には15秒の監視期限を設ける。Gitが最初の出力を返す前に停止した場合もプロセスを終了し、差分取得失敗を返す。待機中の標準出力を模擬して期限で解除されることを個別試験した。

同一パスを複数Artifactが参照する場合、同じ索引バッチ内ではファイル版ごとにSourceを一度だけ構築する。各ArtifactのIDは維持する。完全構築、キャッシュ再読込、検証付き再利用の共有を個別試験した。

同一アンカーに20万件を超える理由がある場合、理由ページは最大4組の走査位置を保持する。前方ページは直前の位置から再開し、後方移動では先頭から再走査する。全理由をメモリへ複製しない。順方向・飛び越し・逆方向と実際の理由ページ応答を個別試験した。

狭幅表示では仕様原文から対応要求を明示選択すると比較ペインへ切り替える。内蔵ブラウザで通常幅の仕様リンク、複数要求選択、RTL逆引き、テーマ切替を確認した。900px以下の切替と画面証跡は追加確認が必要。

起動時のモジュール読込が停止した場合は30秒後に再読込操作を表示する。索引ワーカーは進捗通知が30秒途絶えた場合に終了し、再試行を案内する。進行中の索引通知ごとに期限を更新する。正常起動と仕様リンクの操作を内蔵ブラウザで確認した。通信停止時の画面動作は未検証。

Coreの切断、更新エラー、表示snapshotの旧版化を検出した場合は警告を表示し、ブラウザからの変更要求を停止する。読取表示は保持する。接続回復後に同じ版であれば変更要求を再許可する。Core側の版・セッション検査は引き続き必須。切断と再起動後の警告消去を内蔵ブラウザで確認し、変更要求の抑止と復帰を個別試験した。

検証パタンの関連要求、刺激コード、期待結果の観測リンクは各20件でページ表示する。刺激TraceはフィールドIDで索引化し、各刺激行で全Traceを再走査しない。47件のページ連続性とTrace追加時の索引更新を node tests/field_pages.mjs で確認した。内蔵ブラウザでFIFOの刺激・SVAリンク表示とテーマ切替を確認した。大量データのブラウザ操作は未確認。

比較窓と検証パタンページのcompact応答はsnapshot内でJSONとgzip表現を再利用する。同一キーの同時要求は構築を共有する。索引ごとに最大64件・合計32 MiBのメモリLRUとし、上限超過応答は保存しない。非compact応答と別snapshotには流用しない。初回応答のサイズは引き続き対象窓のTrace数に依存する。個別キャッシュ試験とHTTP再利用試験を実行した。

### 大量の検証リンクの遅延取得

1パタンの有効な刺激・観測リンクが1,024件を超えると、比較窓とパタンページは該当Traceと全アンカーの転送を省き、フィールド別件数と種別ごとの承認済み代表アンカーを返す。リンク一覧は snapshot 固定の pattern-field API で20件ずつ取得する。表示中の比較は取得済み範囲と承認済み代表を利用する。全範囲は各フィールドのページで確認できる。通常サイズは従来の応答を維持する。

フィールド索引は同一パタンの同時構築を共有し、最大4パタン・原則20万参照まで保持する。単独で上限を超える場合は最新1件を保持する。1,100リンクの個別試験とHTTP経路試験を実行した。隔離したFIFOで閾値を0に設定し、内蔵ブラウザで刺激リンク取得、期待結果のSVA表示、テーマ切替を確認した。実SoCの転送量と応答時間は未測定。

遅延取得したリンクから個別Traceのレビューを開ける。レビュー原文は20範囲ずつ取得する。FIFOでレビュー表示を内蔵ブラウザで確認した。承認・却下の書き込みは実行していない。

Traceレビューは snapshot 固定の trace-preview で原文参照を20件ずつ取得する。順序索引は最大32 Trace・原則20万参照まで保持する。原文とTraceの範囲を通してページを構成し、承認時の対象ダイジェストは従来どおり全対象から算出する。FIFO画面とHTTP契約、範囲境界を確認した。

python tests/trace_preview_scale.py --ranges 100000 --samples 30 のWindows 10 / Python 3.10.9 合成測定では、初回順序索引149.90ms、温ページp50 0.0114ms、p95 0.0175ms、max 0.0288ms。非圧縮の合成Trace JSONは4,277,923 byte、ページは379 byte。HTTP、レビュー判定、描画時間は含まない。

実装Traceの範囲参照が比較窓全体で4,096件を超える場合も集約窓を使用する。単一Traceの10,000範囲を python tests/implementation_fanout_scale.py --ranges 10000 --samples 30 で測定した。Windows 10 / Python 3.10.9 で索引136.50ms、初回窓359.29ms、温窓p50/p95/max 0.0742/0.1638/0.2417ms。合成全行JSON 2,064,755 byteに対し窓35,672 byte。HTTP、描画、実ソース解析は含まない。

集約窓の関連理由からTraceレビューを開ける。即時読込と遅延読込の双方で原文表示を確認した。独立した承認操作は未実施。

verified_by Traceは単独1,024範囲超、または比較窓合計4,096範囲超で、関係情報を保持したまま範囲転送を省く。原文と全範囲はTraceレビューで取得できる。単独・複数Traceの境界と逆引きを個別試験した。

単一要求の有効な verified_by が100件を超える場合、比較窓はパタンページへ切り替え、要求の検証Traceを20件ずつレビュー画面で取得する。選択したパタンの観測・刺激Traceも同じ画面からページ取得できる。125 Traceの境界試験、HTTP契約、FIFOの内蔵ブラウザ操作を確認した。

共有パタンの逆引きが1,024要求を超える場合、比較窓から要求ID一覧を省き、pattern-owners APIで20件ずつ取得する。明示要求と verified_by の要求を重複排除して返す。1,025要求の境界試験、HTTP契約、内蔵ブラウザの要求移動を確認した。

比較窓、パタンページ、検証リンク、共有要求、TraceプレビューのAPIを api/openapi.json に記載した。tests/test_browse_http.py の test_paged_browse_responses_match_openapi は実HTTP応答を対応スキーマで検証し、過剰なクエリを400として検査する。
### RTL候補検証の索引共有

RTL候補検証では、解決済みアンカーの範囲索引をロード済みsnapshotごとに一度構築し、並列割当間で共有する。候補の原文照合では、同じ割当範囲の改行正規化結果を再利用する。新しいsnapshotに索引を流用せず、モデル再収集時には破棄する。
### RTL計画の分割永続化

RTL計画はUTF-8 JSONを圧縮し、最大256 KiBのSQLite行に分割して保存する。計画の論理サイズ上限は512 MiB、進捗は別に16 MiBとする。計画と進捗の初回保存は同一トランザクションで行う。復元時は順序、サイズ、SHA-256を検査する。旧JSON形式も読み込める。未処理範囲は計画内の索引で保存し、公開応答では元の範囲情報へ戻す。

Windows / Python 3.10.9 の合成10,000範囲、625割当では、初回保存743.78 ms、更新平均12.71 ms、SQLite 176,128 byteだった。プロバイダー通信とブラウザ描画は測定対象外。計画構築時のPythonオブジェクトはメモリに保持する。
### RTL計画のバックグラウンド実行

WorkbenchのRTLプレビューは `POST /api/v1/tasks/rtl/plan-jobs` でローカル計画を開始し、同じパスの `/{jobId}?snapshot=...` で状態を取得する。`POST .../{jobId}/cancel` はsnapshot IDを受け取り、走査と分割の境界で停止を要求する。計画は同時に1件まで。小規模AST解析中の停止は解析終了後になる。完了時のみ計画を登録し、プレビュー時に外部providerへ送信しない。同期計画APIも維持する。
### AI候補一覧のページ表示

AI候補画面は初回表示時にファイル・パタン・レビューリンクの検索一覧を構築する。選択肢は50件ずつ表示し、検索は4096件ごとに処理を譲って古い検索を取り消す。複数ファイルの選択はページをまたいで最大64件保持し、選択済み項目から解除できる。10万件の合成一覧でページ境界と検索取消を試験した。
RTL計画は合計100万範囲を上限とする。ファイルサイズと分割幅から求めた最小範囲数が上限を超える場合は走査前に拒否する。設計単位境界による追加分も生成時に検査する。対象ファイルを分けるか `maxSliceBytes` を増やして再計画できる。
### RTL表示の字句着色

RTL表示は取得済みウィンドウ内でコメント、文字列、キーワード、数値を区別する。選択範囲をUTF-16位置へ変換して同じ着色を重ねる。ウィンドウ先頭より前の複数行コメント状態は不明なため、着色は表示補助として扱う。リンクと構文判定はCoreの解析結果を使用する。内蔵ブラウザでFIFOの関連RTLジャンプと両テーマを確認した。
部分再描画はウィンドウ全体の字句状態を再利用する。次のウィンドウが既存の行と重なる場合は、その行の状態から着色を継続する。直接ジャンプで先行状態がない場合の制限は残る。選択切替と関連範囲へのジャンプを内蔵ブラウザで確認した。

表示窓が 32,768 UTF-16 コード単位以上の場合、字句解析を専用 Web Worker で実行する。表示要求が取り消された場合は Worker を終了する。Worker が利用できない場合や失敗した場合は同期解析に戻るため、その環境では入力応答が遅くなる可能性がある。内蔵ブラウザで合成 RTL の表示と行移動を行い、Worker スクリプトの取得を確認した。

索引作成時の SystemVerilog アンカーはファイルと設計単位でまとめて解決する。入力順に複数モジュールが交互に現れても、同じモジュールの AST を繰り返し構築しない。256 件ごとに取消を確認する。曖昧・欠落の診断は個別 ID に記録する。実 pyslang を使った選択解析の再利用と、曖昧・取消を `tests/test_sv_anchor_batches.py` で確認する。

900px 以下では「仕様」「比較対象」で表示を切り替えられる。「左右比較」を有効にすると両ペインを同時表示する。狭い画面ではコードを各ペイン内で横スクロールできる。関連線の描画は狭い画面では省略し、範囲強調と関連ジャンプを維持する。

内蔵ブラウザの 760px 幅で同期 FIFO の左右併記、関連 RTL ジャンプ、ライト・ダーク表示を確認した。検証後に一時的な表示幅を解除した。

関連 RTL への移動時は、強調範囲が横方向に見えなければ開始位置へ追従する。範囲がペインより長い場合は開始位置が見えている間は横位置を維持する。縦横の位置を同じフレームで計測してから更新する。`tests/pane_scroll.mjs` と `tests/pane_center_queue.mjs` で確認し、行頭コメント付きの評価用 FIFO を内蔵ブラウザで操作した。

長行の通常プレビュー外に関連式がある場合、RTL ペイン上部に対象列の抜粋を取得して強調する。抜粋は最大512文字で、全文の列移動には既存の列表示を使う。5000列を超える位置の評価用アンカーを内蔵ブラウザで確認した。元ファイルは読み取り専用で扱う。

仕様抽出、変更影響、RTL のプロバイダー実行では、割当ごとに最大8個の原文ファイルハンドルを再利用する。各範囲の読取前後に版を確認し、割当終了時と例外時に閉じる。本文のダイジェストは送信前に検証する。`tests/test_source_range_reader.py` と個別の RTL・仕様実行テストで確認した。外部送信は既定で無効のまま。

RTL 分割時の JSON 本文サイズは、通常の UTF-8 を再シリアライズせず、引用符・制御文字のエスケープ分を加算して求める。不正 UTF-8 は従来の置換文字による計算に戻す。乱数と制御文字を含む一致試験を `tests/test_json_text_size.py` に置く。Windows 上の合成 RTL 256 KiB × 64 回では従来約420 ms、変更後約189 ms だった。実設計全体の処理時間を示す値ではない。

RTL 分割は設計単位の区間内を連続読み取りし、UTF-8 境界の先読みを次の範囲へ繰り越す。意味区間が文字の途中で切れる場合は拒否する。並行計画の待機は残り範囲数ごとに分離し、所有者の取消時は待機者自身の取消状態に応じて再試行する。成功済みの分割結果は引き続き共有する。`tests/test_rtl_cache_wait.py` で予算差、取消、境界を検証する。

65,536範囲を超える完全なRTL計画は、SQLiteに最大4096範囲ずつ保存する。復元時はチャンク順序、全体チェックサム、連続範囲、元ファイルサイズを検証し、破損時は再構築する。チャンクキャッシュの論理データ総量は256 MiBまで。`tests/test_rtl_partition_chunks.py` で復元と破損を確認した。Windows の合成7万範囲では構築・保存3.12秒、復元1.37秒だった。実設計全体の性能値ではない。

関連バーのRTL範囲ボタンはRTL表示へ切り替え、ピン留め対象の先頭の解決済み範囲を開く。検証パタン表示からの切替も仕様のスクロール位置を保持する。新しい表示操作は取得中の関連ジャンプを取り消す。大量の未解決範囲を走査する際は256件ごとに処理を譲る。`tests/related_navigation.mjs` と同期FIFOの内蔵ブラウザ操作で確認した。

Git版比較では原文キャッシュの使用期間を保持し、追い出し後も読取中の一時ファイルを維持する。差分計算は別の版・ファイルと並行でき、同一キーの計算は共有する。`tests/test_diff_concurrency.py` で追い出し中の読取と並行計算を確認した。

Git差分の長行は先頭4096バイトまでを表示し、省略バッジを付ける。UTF-8文字の途中は表示しない。差分行の横スクロールとキーボード操作を可能にする。`tests/test_source_diff.py` の実Git長行試験と内蔵ブラウザで確認した。

RTL割当の仕様コンテキストは組み立て中に256 KiB上限を検査する。超過時はRTL走査を開始せず、要求とアンカーの処理中も取消を確認する。最終エンベロープも上限検査する。`tests/test_rtl_context_limits.py` で早期拒否と取消を確認した。

RTL割当の取消は各原文読取の前後とプロバイダー呼出直前にも確認する。送信済みの通信は取り消せない場合があるため、応答後にも確認し、取消された結果を候補として採用しない。未完了範囲は再開対象に残す。
選択解析したRTLの構文索引はsnapshot内で最大32設計単位、合計20万ノードを保持する。
階層表示とポート検査は同じ索引を共有し、同時要求の同一設計単位の解析をまとめる。
設計単位の境界走査はファイルごとに再利用する。
`tests/test_module_index_cache.py` と `tests/test_sv_anchor_batches.py` で退避・共有・走査回数を確認する。
`parse_module` の選択設計単位は最大32MiBまで構文解析する。全体解析の設計単位上限は8MiB、
索引ノード上限は10万のまま。上限超過時は診断を返す。
Windows上の9,434,916バイトのコメント主体の合成モジュールでは選択解析が成功した。
全体解析は上限診断を返した。実RTLのノード密度やメモリ使用量を示す計測ではない。
定義ジャンプの参照開始位置とモジュール参照開始位置を、それぞれ原文1バイトにつき1ビットの配列で保持する。クリック時は最大513バイトを読み、ASTが記録した開始位置と照合する。256バイトを超える識別子は対象外とする。
同一設計単位の同時解析は共有する。Workbenchはバックグラウンド照会を使用し、準備中の表示と取消を可能にする。照会結果は版・座標ごとに共有し、待機枠と保存件数を制限する。
合成RTLの100,001代入、原文2,100,072バイトで2配列は525,018バイトだった。初回は約32秒を要した。構文木や宣言索引を含むプロセス全体のメモリ計測ではない。
slang側で対象ノード種別を絞り、関数等の対象外範囲をまとめて除去した後の同一入力では、初回23.8秒、再照会2.2ミリ秒だった。各1回の参考計測で、環境差を含む。
再現には `python -B tests/bench_sv_navigation.py --assignments 100001` を使用する。
マクロ呼び出しの開始位置もビットマップで保持する。単一原文64 MiB、プロファイル合計64 MiB、定義・undef・includeの合計10万件を上限とする。呼び出し件数はこの上限に含めない。条件付き定義や曖昧なincludeは従来どおり移動を停止する。`tests/test_sv_macros.py` は10万件を超える呼び出しを検査する。
原文検索は CRLF を含む長行でも Unicode 列位置に対応するバイト位置を保存し、
次ページの検索を途中から再開する。`tests/test_source_search.py` で日本語を含む長行の再走査がないことを確認した。
ローカルの選択範囲もリモート範囲と同様に、4座標の転送可能な数値配列で描画Workerへ渡す。
Workerは重複範囲を統合した配列を返す。`tests/highlight_jobs.mjs` で転送形式と表示範囲の一致を検査する。
大規模スナップショットではアンカー数を確定してから遅延取得を選ぶ。
遅延取得時は初期カタログ用のアンカー辞書を生成しない。小規模時の位置情報と大規模時の範囲検索を `tests/test_lazy_anchors.py` で確認する。
実装影響と根拠ページは `implemented_by` / `allocated_to` 専用の索引を使う。
大量の検証リンクがある要求でも、実装影響の取得時に検証リンクを走査しない。
`tests/test_compact_impact.py` で1万件の無関係なリンクを含む場合を検査する。
描画範囲APIはsnapshot内で応答を共有する。クエリ順序を正規化し、同一範囲の座標抽出・直列化・圧縮を再利用する。
既存の32 MiB・64件の共有キャッシュ上限を適用する。`tests/test_browse_http.py` で再利用と形式一致を確認する。
RTL範囲の関連検索はUnicode列の半開区間を使い、完全一致・包含・部分重複を区別する。
画面の範囲選択または行列入力から検索できる。アンカーと関連要求はそれぞれページ取得する。
範囲索引はsnapshot内で遅延構築し、同時構築を共有する。`tests/test_selection_ranges.py` とHTTP試験で境界を確認する。
初回構築はバックグラウンドで実行する。APIは準備中に202、同時構築枠が埋まった場合に429を返す。
画面は準備状態を表示して再取得し、ダイアログを閉じると待機を停止する。共有索引の構築は継続して再利用する。
構築失敗は503を返し、再試行できる。同一snapshot・artifactの構築共有と失敗後の再試行を試験する。
原文検索ではASCII区間の一致有無をバイト検索で先に調べ、一致がない場合は行・列を更新して進む。
Unicodeや単独CRを含む区間、一致がある区間は通常の検索経路で処理する。
Windows / Python 3.10.9 の合成CRLF RTL 6万行、存在しない識別子の検索5回の中央値は23.76 ms、
従来の文字走査は226.64 msだった。索引構築・HTTP・ブラウザ描画は含まない。
範囲索引は行・列を整数に詰め、64 bitに収まる場合は座標と区間木を数値配列で保持する。
Windows 10 / Python 3.10.9 の合成5万範囲では、追加索引の追跡メモリ約9.2 MB、
温検索30回のp95は0.117 msだった。構築2.83秒はtracemalloc有効時の値で、元データとHTTP・描画は含まない。
再測定は `python tests/selection_scale.py --anchors 50000 --samples 30` で行う。
全体原文検索はsnapshot固定のサーバーカタログを使用し、1要求で最大32ファイルを検索する。
未完了の長いファイルは行・列カーソルを返し、画面は一致または終了まで再取得する。
取消は既存の原文検索と同じ検索IDを使う。`tests/test_global_source_pages.py` とHTTP・画面ヘルパー試験で確認する。

固定原文の索引をディスクから復元するときは、索引のチェックサムと原文のSHA-256を確認する。原文が同じサイズ・更新時刻で書き換えられても旧版として開かない。検証済み索引はメモリ内で再利用する。同じ原文の同時復元は検証を共有し、異なる原文の検証は同時2件までとする。`tests/test_source_archive.py` で破損と並行復元を確認する。

Markdown表は外枠のない形式も区切り行から認識する。列は外部CSSの自動列配置を使い、CSPで禁止されるインラインスタイルを生成しない。内蔵ブラウザで列の横並びと関連ジャンプを確認した。ライト・ダークの証跡は `.sael-cache/ui-evidence/markdown/` に保存した。`node tests/markdown_line.mjs` でレンダラーを確認できる。

原文の行窓APIはSHA-256と開始行をキーに、直列化・圧縮結果を共有する。上限は16 MiB・256件とし、キャッシュ利用時も前後で原文のstatを確認する。同一ページの同時取得は一度だけ構築する。`tests/test_source_window_cache.py` は再利用と変更拒否を確認する。

RTL計画の初回チェックポイント保存は256要素ずつJSON化し、圧縮器へ渡す。全範囲の中間JSON構造を複製せず、v2の復元形式を維持する。Windows / Python 3.10.9 の合成10,000範囲では初回保存が876.14 msから261.35 msになった。プロバイダー通信と画面描画は測定対象外。`tests/test_compact_checkpoint.py` で従来形式との一致と復元を確認する。

識別情報を持つRTLチェックポイントは起動時に計画を展開せず、対象ジョブの初回取得時に復元・検証する。旧形式は起動時に復元する。合成10,000範囲の測定ではState起動13.71 ms、初回ジョブ復元654.18 msだった。復元コストは初回取得に移る。`tests/rtl_plan_scale.py` は両者を分けて測定する。

RTLジョブの起動用要約はチェックポイント本文と同じSQLiteトランザクションで保存する。要約がない既存形式は起動時に移行する。コンパクトな進捗応答はジョブ状態と結果の更新に応じて再構築し、同一状態のJSONと圧縮結果を共有する。キャッシュ上限は8 MiB・16件。`tests/test_compact_checkpoint.py` と `tests/test_browse_http.py` で復元、更新、HTTP応答を確認する。

RTL実行画面は候補本文を含まない進捗をポーリングし、結果バージョンまたは状態が変わったときに候補を取得する。候補と未解決checkpointは20件ずつ表示する。要求・パタン・checkpointの保存理由と確認入力はページ移動中も保持する。ページ境界は `node tests/task_catalog.mjs` で確認する。

PDF/DOCX原本のハッシュは同じパスを重複計算せず、最大4並列・待機8件で取得する。通常の差分更新はstat一致時に前回のハッシュを再利用する。検証更新と全再構築では原本を再読込する。読み取り中の変更は無効とし、取消はチャンク境界で確認する。`tests/test_document_source.py` で再利用、再検証、取消と変更検出を確認する。

関連範囲のキーボード移動は、表示窓ごとの要素一覧と位置索引を再利用する。原文の再描画時に索引を破棄し、次の操作で再構築する。`tests/mapped_keyboard.mjs` で連続移動と無効化を確認する。

関連線は各ペインで可視の端点を最大8件描画する。省略数は線の近くとボタンの説明に表示する。可視端点の探索は順序索引で画面外を飛ばす。`tests/link_overlay_mutations.mjs` は10万件の模擬位置で探索範囲と省略数を確認する。

遅延アンカー取得中に別の選択やキー操作が発生した場合、旧要求を中断し、遅れて届いた結果を選択へ適用しない。逆順応答の模擬試験は `tests/mapped_keyboard.mjs` に含む。

10,000行RTLを30ファイル生成し、各ファイルの初回行窓をローカルHTTPで取得した。Windows 10 / Python 3.10.9 のp95は31.88 ms、同じ窓の再取得は21.19 msだった。[測定結果](benchmarks/source-open-http-2026-12-17.json)はHTTPとJSON復号を含む。索引構築とブラウザ描画は含まないため、画面を開く操作全体の500 ms目標の判定には使わない。再測定は `python tests/source_open_http_scale.py --samples 30` を使用する。
実ファイルの索引と行窓取得は `python tests/source_file_scale.py <UTF-8原文パス> --samples 30` で計測できる。原文は読み取り専用とし、報告には原文とパスを含めない。索引構築、直列化と復元、復元索引からの行窓取得の p50/p95 を分けて表示する。OS キャッシュ、HTTP、ブラウザ描画の時間は含まない。

先読み中の行窓を複数の操作が共有する場合、操作の取消はその操作の待機だけを直ちに終了する。先読みは他の操作に再利用できる。`node tests/source_row_loader.mjs` で取消と共有を確認する。

チェックポイント紐付け候補の実行では、割当内の原文読取ハンドルを再利用する。各範囲の読取前後に原文の版を確認し、送信前に範囲のダイジェストを検証する。

画面切替時は取得済み原文を先に表示し、紐付け情報の準備中であることを示す。情報取得後に通常の比較表示へ切り替える。スクロール中と位置保持の更新では既存の表示窓を維持する。

画面下部の「描画計測を有効化」で、再読み込みせず要求選択とリンク移動の時間を計測できる。「描画計測」から集計を確認・リセット・終了する。途中で有効化した場合、起動時間は測定しない。起動時間も測る場合は `?metrics=1` で開く。計測結果は外部へ送信しない。

`phases.link-overlay` は紐付け線の座標取得と SVG 更新の同期処理時間を示す。ブラウザの実際の合成・画面表示時間は含まない。

大容量 RTL の設計単位走査では、字句状態を変えない行をバッファ単位で読み飛ばす。引用符、コメント、エスケープ、終端キーワードなどを含む行は通常の走査に戻す。Windows / Python 3.10.9 の合成 1,025,000 行、37,513,890 byte では、初回計画が変更前 14.51 秒、変更後 7.88 秒だった。単発測定であり、実 RTL の速度やモデル応答時間は含まない。再現は `python tests/benchmark_rtl_partitions.py --modules 12500 --assignments 80`。字句境界の一致は `tests/test_sv_unit_stream.py` で確認する。

行コメントは開始位置までの字句状態が安全な場合に読み飛ばす。コメント付き合成 RTL では `--modules 3000 --assignments 80 --comments` の初回計画が 6.35 秒から 3.21 秒になった。各１回の測定である。

通常の括弧や除算も高速走査の対象とする。括弧と除算を含む合成 RTL の設計単位索引は、変更前 6.54 秒、変更後 1.55 秒だった。抽出結果の一致を確認した。計画全体の時間ではない。`python tests/benchmark_rtl_partitions.py --modules 3000 --assignments 80 --comments --expressions` で生成条件を再現できる。

字句遷移の候補位置をバイト検索で先に求め、安全な行をまとめて読み飛ばす。`--modules 12500 --assignments 80 --comments --expressions` の合成 71,513,890 byte、1,025,000 行では、初回計画が変更前 14.71 秒、変更後 7.88 秒だった。変更後の永続キャッシュ利用時の計画は 0.079 秒。各１回の測定で、原文索引構築時間は別計測である。

RTL リンク候補の計画では 1 MiB 超の原文を設計単位でストリーム走査する。全体 AST は小さい原文に限定し、必要な単位の構文解析は別に行う。境界を安全に抽出できない場合も固定バイト窓で全範囲を保持する。計画キャッシュの版を更新して旧方式と区別する。合成 2,859,890 byte の例では初回計画が 58.56 秒から 0.39 秒になった。`--verify` は割当先と全範囲のダイジェストも検証する。各１回の測定である。

プロジェクト読込時の SV アンカー解決も、1 MiB 超で対象モジュールが特定できる場合はその単位の AST を使う。パッケージ等の非修飾宣言は、版が一致する場合も同名宣言を見落とさないよう、識別子を含む全候補単位を上限付きで解析し、指紋で解決する。単位外にも識別子がある場合、候補が上限を超える場合、選択解析が不完全な場合は全体解析経路に戻る。Windows の対象試験で選択解析、版変更、同名宣言の曖昧性を確認した。
非修飾宣言の索引作成では、同一ファイルの識別子候補を一度の逐次走査で収集する。チャンク境界をまたぐ識別子も対象に含める。候補数、走査一致数、解析サイズの上限を超えた場合は全体索引へ戻る。対象試験は `tests/test_sv_unit_stream.py` と `tests/test_sv_anchor_batches.py` に含む。

Windows の合成 2,156,890 byte、100 識別子の一回測定では、個別走査 2.586 秒、一括走査 0.112 秒だった。候補結果の一致を確認した。設計単位の境界索引構築時間は含まない。再現コマンドは `python tests/benchmark_sv_candidates.py`。

原文ウィンドウを再利用する際は、表示中の行のハイライト範囲を比較し、変化した行だけを更新する。Markdown の整形表示を切り替えた場合はウィンドウを再描画する。範囲差分の対象試験は `node tests/source_window.mjs`。

版比較とレビュー出力の画面は初回操作時に読み込む。読込中の連続操作はまとめ、失敗時は再操作で再試行する。動作の対象試験は `node tests/lazy_action.mjs`。

承認済みRTLリンクの座標変換は、ファイルごとにスコープ付きリーダーを共有する。Unicode列とCRLFをバイト位置へ変換し、処理前後に原文の版を確認する。大きすぎる行ブロックは通常の上限制御付き読取に戻す。`python -m unittest discover -s tests -p test_source_columns.py` で座標の一致を確認できる。

4,096範囲以上の密な8桁連番IDでは、割当実行時の所属照合に32ビット位置配列を使用する。原文範囲・ハッシュを含む全フィールドを比較する。非連番や異なる接頭辞は従来の集合に戻す。Windowsの合成10,000範囲では索引追加割当約44 KB、集合約657 KB、構築時間はそれぞれ約194 ms、26 msだった。`tracemalloc` 有効時の単回測定で、原文とproviderの処理時間は含まない。[測定記録](../evidence/core/rtl-membership-scale.json)を参照。

RTL実行待ちと失敗の管理では、範囲ごとの参照を複製せず割当位置を整数配列で保持する。失敗した範囲は最終結果に展開する。個別の失敗診断は100件まで表示し、超過分は件数で示す。未処理範囲は省略しない。

仕様抽出とRTL関連候補の応答検証では、同一ファイルの版固定リーダーを応答内で再利用する。複数行の引用も上限付きで読み、終了時に原文の版を再確認する。8ファイルを超える場合は通常の版確認付き読み取りへ戻る。UTF-8・CRLF・途中変更は `tests/test_source_columns.py` で確認する。

承認済みRTLリンクがない場合、利用者が「候補を表示」を押すと有効な提案の先頭範囲を候補プレビューとして表示する。未承認候補と明示する。要求や比較対象を切り替えると候補表示を解除する。承認状態や検証結果は変わらない。手動ジャンプ中は自動移動しない。

検証コードの追従でも承認済み範囲を優先し、ない場合は明示操作で候補プレビューを利用できる。RTLとパタンの併記欄ではSVA範囲の選択肢ごとに承認と未承認候補を表示する。大量リンクでは取得済み範囲の件数を示す。

大量リンクを遅延取得するパタンでは、項目・成果物種別ごとに承認済みと未承認の先頭範囲を別々に返す。候補表示には全リンクの取得を必要としない。HTTP契約は `test_deferred_pattern_field_http` で確認する。

パタンの集計はリンク本文の配列を作らず逐次処理する。項目ページは最大8件の再開位置を保持し、順送り時に先頭から再走査しない。Windows / Python 3.10.9 の合成3万リンクでは、メモリ計測有効時の集計389ms、20件ずつ3ページの取得0.89ms、追加ピーク約26KBだった。索引本体とHTTPは測定対象外。再現には `python tests/pattern_field_scale.py --links 30000` を使う。

FIFOの比較データは `python -m unittest discover -s tests -p test_api_read.py` の対象試験で、仕様原文、write受付RTL式、パタンのCP-01、SVA原文と提案状態をAPI経由で照合できる。

表示範囲の統合とソートでは共有キャッシュロックを保持しない。空の対象と複数Artifactでも集計を公開する。並行取得と停止の回帰試験は `tests/test_impact_range_lock.py` を参照。

初回応答では有効範囲をArtifact別に集計し、表示要求のあったArtifactだけをソート・統合する。同じArtifactの同時構築は共有し、別Artifactの構築中も集計を取得できる。Windows / Python 3.10.9 の合成10万範囲では全Artifact統合約3.23秒に対し、集計約115ms、4分割中1Artifactの初回統合約562msだった。各1回の測定で、HTTPと描画は含まない。再現には `python tests/impact_ranges_scale.py --anchors 100000` を使う。

範囲索引は座標タプルと二分探索を使い、表示窓の範囲だけ応答用レコードへ変換する。単一行の索引も行ごとの辞書を作らず座標順に保持する。同条件の測定では集計79ms、1Artifactの初回統合266msだった。重複・交差範囲の結果は独立した参照実装と照合する。

表示窓に複数行と単一行の範囲が混在する場合も、Coreは座標順で返す。Workerは転送された範囲が既に整列済みで互いに離れている場合、そのバッファを再利用する。重複や未整列の入力は従来どおり整列・統合する。
RTL 未処理範囲の compact／詳細応答の追加割当量は `tests/rtl_plan_scale.py` の `compact_projection_peak_bytes` と `full_projection_peak_bytes` で比較できる。`tracemalloc` による処理中の Python 割当量を測り、既存の入力オブジェクトとブラウザ・provider は含まない。Windows の合成 10,000 範囲の結果は [測定記録](../evidence/core/rtl-compact-projection-scale.json) に示す。


## 大規模画面の検索欄と明示ジャンプ

要求が100件を超えると追加される検索欄を水平表示に限定し、関連バーは横スクロールにする。明示ジャンプの中心寄せが完了するまで、スクロールによる原文窓の移動を抑止する。再描画が重なってもジャンプ先を引き継ぐ。

Windows 10、Edge 159、1920×1080、合成1万要求・5万Trace・100万RTL行の30回計測では、仕様表示 p95 138.4 ms、明示リンクからRTL表示 p95 130.9 ms、両操作の合計 p95 217.4 ms。原文窓スクロールは p95 59.8 msだった。リンク先行が表示領域に入ったことも確認した。自動追従の時間と実SoCの性能はこの測定に含まない。[測定記録](benchmarks/browser-linked-jump-scale-2026-12-20.json)

`python tests/browser_scale.py PROJECT --allow-bundles --channel msedge` で合成バンドルを測定できる。索引済みローカル測定サーバーには `--url http://127.0.0.1:PORT` を指定して再利用できる。


### 承認リンクの自動追従

`python tests/browser_scale.py PROJECT --allow-bundles --auto-follow --channel msedge --samples 30` で、選択から仕様と承認済みRTLが表示されるまでを測る。合成プロジェクトにはウォームアップを含む32要求分の承認記録を用意する。表示された承認リンクの行がRTLペイン内にあることを確認する。

Windows 10、Edge 159、1920×1080、合成1万要求・5万Trace・100万RTL行の30回計測で、仕様表示 p95 61.4 ms、承認RTL自動追従 p95 138.7 ms。ローカルHTTPとDOM更新後の2フレームを含む。合成承認は性能評価専用で、人による設計承認を示さない。実SoCでの性能は未検証。[測定記録](benchmarks/browser-approved-follow-scale-2026-12-20.json)

### 初回比較の先行取得

カタログ Worker はアプリのモジュール読込と並行して開始し、初期メッセージを引き継ぐ。Worker は自身の解析モジュールと snapshot を並行取得する。通常起動時は既定要求の比較窓を表示索引構築中に取得し、承認済み直接リンクがある場合は対応する原文窓を先読みする。URL 指定時はこの先読みを行わない。取得失敗時は通常経路に戻る。

Windows 10、Edge 159、1920×1080、DPR 1、公開済み合成索引（1万要求・5万 Trace・100万 RTL 行）の同一コンテキスト30回で、左右の関連情報取得後の描画までを計測した。変更前は p50 1502.9 ms、p95 1717.3 ms。変更後は p50 1473.2 ms、p95 1644.3 ms、30回成功だった。**p95 1500 ms の目標は未達。** 実行間の変動があり、この差だけで改善量を確定できない。実プロジェクトのコールド起動は未測定。

[変更前](benchmarks/browser-startup-before-prefetch-2026-12-20.json) · [変更後](benchmarks/browser-startup-parallel-2026-12-20.json)。再測定は `python tests/browser_startup_scale.py --url http://127.0.0.1:PORT --channel msedge --samples 30 --report REPORT.json`。未描画の試行は失敗として記録する。

同じ環境で承認RTLの自動追従を再測定した結果は p95 169.3 ms だった。150 ms の目標を超えている。前回の138.7 msとの差には実行時の変動も含まれ得る。[再測定記録](benchmarks/browser-follow-prefetch-2026-12-20.json)

### 原文描画窓の縮小

選択時の RTL DOM 更新が重いことを確認し、表示窓を画面高さに応じた行数へ変更した。1920×1080 では従来96行から59行となる。32行の重複とスクロール位置の保持を維持し、非常に高い画面では行数を増やす。原文取得範囲と表示行数は別管理する。

同じ合成索引と Edge で30回測定した結果は、承認RTL追従 p95 156.5 ms、両ペイン p95 156.6 ms、スクロール p95 54.3 ms。DOM カウンタは 6,851 nodes だった。追従の150 ms目標は引き続き未達。[測定記録](benchmarks/browser-follow-viewport-2026-12-20.json)。行窓の前進・後退と実ブラウザの100/125/150%ズームを個別に確認した。

### 構文解析と関連情報取得の並行化

RTL の前後状態を原文取得と並行取得し、原文到着後は関連情報の応答を待たずに構文解析を開始する。関連情報が取得済みなら原文プレビューの DOM 再構築を省く。関連情報の取得失敗時は従来どおり未確認として表示する。

同じ合成索引、Windows 10 / Edge 159 / 1920×1080 の30回測定では、承認RTL追従 p95 103.9 ms、両ペイン p95 103.9 ms、スクロール p95 54.2 ms だった。[測定記録](benchmarks/browser-follow-parallel-2026-12-20.json)。測定環境の変動があるため、実SoCの性能保証には使用しない。

### アプリモジュールの先読み

HTML の `modulepreload` でアプリとその依存モジュールの取得を先行させる。同一の公開済み合成索引、Windows 10 / Edge 159 / 1920×1080 / DPR 1、同一コンテキストの各30回では、先読み前 p95 1652.5 ms、先読み後 p95 1447.7 ms、p50 1209.3 ms、最大1654.1 msだった。左右表示は30回成功した。p95 の1500 ms目標を今回の測定では満たした。ブラウザキャッシュと実行環境の変動を含み、コールド起動や実SoCは未検証。[先読み前](benchmarks/browser-startup-current-2026-12-20.json) · [先読み後](benchmarks/browser-startup-preload-2026-12-20.json)

### RTL 複数信号候補の集計

同じ構文索引に対する複数信号検索は、投稿件数の合計が1024以上の場合にモード別の疎な256件ブロックを構築する。モジュール単位のマスクと論理和で重複を除いた総数を求め、表示上限まで原文順に取り出す。入れ子のスコープと小規模検索は従来の走査を使用する。単一信号検索は追加索引を構築しない。

30,000件の合成読取り候補を使ったローカル測定では、追加索引構築を含む初回320.2 ms、従来のマージ162.8 ms、構築後0.6 msだった。検索内部のみの測定で、構文解析・HTTP・画面描画は含まない。`python tests/benchmark_rtl_candidate_union.py` で再測定できる。`tests/test_rtl_candidate_search.py` でブロック境界、重複、モジュール別件数と原文順を照合する。

### RTL 計画の再起動と進捗取得

再起動後の進捗 API は SQLite の要約を使用し、計画の展開を遅延する。割当内容の取得や再開時には計画を展開してダイジェストを検査する。

Windows 10 / Python 3.10.9 の合成10万範囲、6250割当の単回測定では、状態起動17.25 ms、要約取得0.04 ms、初回計画展開2480.39 ms、初回保存2052 msだった。ブラウザとプロバイダの時間は含まない。初回展開は引き続き待ち時間がある。[測定記録](../evidence/core/rtl-plan-100k-restored-progress.json)

再測定は `python tests/rtl_plan_scale.py --ranges 100000 --updates 1 --report REPORT.json` を使用する。

### モデル別の推論設定

Provider 設定の `reasoningEffort` で low / medium / high / xhigh / max を指定できる。省略時は API の既定値を使用する。設定例では Astra を high、Sol を medium とする。処理時間や品質は実 API で未測定。外部送信許可は従来どおり必要。

[OpenAI モデル仕様](https://developers.openai.com/api/docs/models)

### RTL 計画のストリーム切替

RTL 候補計画では 512 KiB 超を設計単位のストリーム走査へ切り替える。全 byte を保持し、必要な単位の解析は別に実行する。SV アンカー解決の閾値は独立している。

Windows / Python 3.10.9 の合成 1,045,768 byte で、従来の全体解析を含む計画準備は 18,827 ms、切替後は 1,589 ms だった。各単回の測定で、実プロジェクトやモデル通信時間を含まない。[切替後](../evidence/core/rtl-workbench-routing-1mib.json) · [16 MiB](../evidence/core/rtl-workbench-routing-16mib.json)

`python tests/rtl_wire_scale.py --mib 16 --workbench-route` は実際の計画準備、モデル割当、全範囲のハッシュと連続性を検査する。モデル呼出しは行わない。

### コメントの多い生成 RTL の走査

ストリーム境界走査は、行コメント前のコードに文字列・エスケープ・ブロックコメント等の境界がなければ、反復行をまとめて読み飛ばす。特殊文字を含むコードは通常の字句解析へ戻す。

Windows / Python 3.10.9 の合成16 MiBで計画準備は 4,583 ms から 2,830 ms だった。各単回の測定で、同じ行を繰り返す生成入力に限る。[測定記録](../evidence/core/rtl-workbench-routing-bulk-comments.json)。実RTLの速度は未検証。

### RTL 設計単位索引の再利用

512 KiB 超の RTL の完全なモジュール境界を、内容ハッシュと索引形式版をキーにローカル SQLite へ保存する。再利用時は checksum、座標、原文の版を確認する。破損・未対応・キャッシュ障害時は原文を再走査する。中断・不完全な走査は保存しない。最大8件、1件16 MiBまで保持する。

Windows / Python 3.10.9 の合成16 MiB、334単位の単回測定は初回635 ms、再利用12 msだった。原文索引作成時間は含まない。[測定記録](../evidence/core/sv-unit-cache-16mib.json)。再測定は `python tests/sv_unit_cache_scale.py --mib 16` を使用する。

独立した空キャッシュを使う30回測定では、初回 p50 558.89 ms、p95 622.44 ms、最大636.57 ms、再利用 p50 10.51 ms、p95 11.25 ms、最大11.26 msだった。OSのファイルキャッシュは共有する。原文索引作成とブラウザ描画は測定対象外。[全試行](../evidence/core/sv-unit-cache-16mib-30runs.json)。再現は `python tests/sv_unit_cache_scale.py --mib 16 --runs 30 --report <出力先>` を使用する。
# 大規模な仕様アンカーの表示

要求の仕様アンカーが5,000件を超える場合、比較用の内部カタログは初期位置と件数を返す。原文の強調範囲は `source-ranges` から表示行・列の範囲に限定して取得する。個別IDと根拠は `trace-dock-sources` またはレビューのページ取得で確認する。索引はスナップショット単位で再利用する。

取得した範囲は描画用の座標であり、個別アンカーの承認や検証結果を示さない。個別の根拠を確認する操作には原文アンカーのページを使用する。仕様とRTLのスクロールは独立とする。

Core の合成計測は `python -B tests/benchmark_requirement_sources.py --anchors 100000 --samples 100` で実行できる。Windows 10 / Python 3.10.9 の今回の測定では、初回索引と取得が約755ms、再取得の p95 が約1.41ms だった。ブラウザ描画、HTTP、初期カタログ構築は測定対象外。

「関連仕様ファイル」では選択要求に紐付くファイルを検索・ページ移動できる。選択すると最初の関連行を開き、同じ要求の強調表示を維持する。内部の `source-files` はファイルごとの件数と先頭行を50件ずつ返す。

各ファイルの「範囲一覧」から行・列を指定した関連箇所へ移動できる。`source-locations` は要求とファイルを固定し、原文位置順に50件ずつ返す。各項目のIDと座標は登録アンカーに由来する。

### 関連マップの範囲ページ

関連マップの RTL 範囲は 10 件ずつ表示する。大規模な要求では既存の版固定された関連範囲 API から 100 件単位で取得し、直近ページを再利用する。ページ移動は比較ペインの選択を変更しない。検証パタンは選択した要求ごとに 4 件ずつ表示し、観測コードはパタンと観測点を選んで 10 件ずつ閲覧する。要求選択には読み込み済みの子要求を最大 128 件含む。承認と候補を区別する。回帰検査は `node tests/relation_map_render.mjs` を使用する。

### 検証パタン候補の容量別分割

検証義務は最大50件を基準にまとめ、UTF-8 JSON が設定上限を超える場合は義務単位で再分割する。要求・既存パタンの根拠は各分割に保持する。1義務の文脈も上限を超える場合は計画エラーとする。分割位置は snapshot と容量上限に固定し、同一版のページ再開で再利用する。検査は `python -B -m unittest discover -s tests -p test_pattern_obligation_coverage.py` と `test_pattern_job_resume.py` を使用する。

### 承認 RTL がない場合の追従

追従中に解決済みの承認 RTL がない場合、右ペインに理由を表示する。候補は明示操作で表示でき、独立したファイル選択も可能。Follow OFF では現在のファイルを維持する。

### 仕様インベントリの原文読み込み

仕様インベントリは原文全体を複製せず、32行単位の窓を最大64個、目安8 MiBで再利用する。単一窓が上限を超える場合はその窓のみ保持する。複数行の単位と生成済みインベントリは引き続きメモリを使用する。版変更は構築前後に検査する。

### インベントリのページ保存

API は分類済み単位を一時ファイルに逐次保存し、位置と状態別のオフセットを保持する。ページ取得時に必要な単位だけを復元する。一時ファイルはスナップショットのキャッシュと参照の寿命に従って解放する。重複 ID の出現数と長い複数行単位は引き続きメモリを使用する。

Windows / Python の合成2万単位では、tracemalloc のピークは従来約36.2 MB、ページ保存約2.2 MB。構築時間は計測下で約5.19秒と7.72秒。HTTPと実ファイル読み込みは含まない。再現は python -B tests/benchmark_source_inventory.py --sections 10000。

### 関連線の画面範囲再利用

直近32範囲の関連解決結果を再利用し、関連データや表示行が変わると破棄する。Windows / Node 24 の合成5万リンク、16範囲の往復1,600回では、解決呼出しが1,600回から16回に減った。CPU計測のp95は約106.2 msから18.7 ms。DOM、HTTP、描画は計測外。再現は node tests/trace_resolution_revisit_scale.mjs 50000。
