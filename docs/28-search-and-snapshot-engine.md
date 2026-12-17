# 28 大規模検索・増分索引・snapshot詳細仕様 v0.6

原文ウィンドウはブラウザ内のメモリに最大8件、推定2 MiBまで保持する。参照時に利用順を更新し、上限を超える場合は最も古い範囲から破棄する。単独で上限を超える範囲は保持しない。同一URLの取得は共有し、全利用者がキャンセルした場合に通信を中止する。先読みが継続中の場合は画面操作のキャンセルで先読みを中止しない。

20のAPI/DB契約と18の規模別評価を補完する。MVPは単一project/profileの整合した索引と検索。増分最適化は後続段階へ分離可能。ただし誤った版表示はどの段階でも禁止。

## 1. snapshotの同一性
snapshot IDはproject ID、profile digest、対象ファイルの正規化相対パスと生バイトSHA-256、schema/parser/normalizer版を正規化して算出。Git commit、dirty状態、作成日時は表示メタデータとして保持する。列挙順や作成時刻だけで異なる内容IDを発行しない。改行を変更してハッシュを計算しない。
初回snapshotロードとバックグラウンド更新は非同期jobとして扱い、ユーザーが協調キャンセルできる。キャンセル・失敗時は旧snapshotを維持し、offset SQLiteへの部分結果を書かない。読み込み中に対象ファイルが変化した場合は再読込または作成中断。異なる時点の内容を混在させない。旧snapshotを開くときは当時の原文を使用し、現行ディスクのソースに旧行番号を適用しない。

## 2. 変更検出・依存
ファイル監視は通知欠落、rename、連続保存、一時ファイルを考慮。通知は最適化に限り、確定はmanifest比較。mtime/sizeだけで同一性を保証しない。debounceは250msを初期候補、連続変更時の最大待ち時間を設定。生成索引、個人設定、ignore対象は除外。完全再索引を常に提供。
Coreは起動時と更新時に生バイトを検証する。永続索引は内容ハッシュが一致した場合に再利用し、不一致のファイルだけを再構築する。検証は上限付きworkerで行う。
稼働中は画面ポーリングを契機に、通常5秒間隔のstat確認と300秒間隔の生バイト検証をバックグラウンドで行う。同一内容なら公開済みsnapshotを維持する。検証中のキャンセル・失敗では旧snapshotを保持する。大規模なネットワークストレージでは内容検証の完了まで追加時間がかかる。

|入力変更|最低限再評価する範囲|
|---|---|
|Markdown|block/source map、要求、関連リンク|
|Requirement|受入条件、親子、義務、パタン、証跡|
|SV|compilation unit、symbol/AST、anchor、参照元|
|include/package/define|依存unit、profileの意味解析、幅・階層|
|parameter/profile|当該profileの意味解析、リンク、証跡|
|VerificationPattern|checkpoint、義務、checker、証跡|
|Review/Waiver|対象の承認、適用性、診断、集計|
|EvidenceRun|checkpoint結果、鮮度、ログ検索|
依存情報が不足すれば保守的に再解析。全再索引と増分結果の同一性を試験する。

## 3. 原子的公開
jobはqueued→reading→parsing→resolving→checking→publishing→completed。failure/canceled時は作業DBを破棄し旧snapshot維持。部分解析はpartialとして正常範囲と未解析範囲を記録。完成したDBだけを原子的に公開。
現行と直前の最低2版を保持。開いている旧版のpin、容量上限、再現不能なdirty snapshot削除の確認は後続。UIは要求時のsnapshot/profile/tokenが一致する応答だけを採用。

## 4. 検索
グローバル検索はID/章/原文/RTL識別子/ファイル/パタン/checkpoint/診断。IP、種別、profile、状態、pathで絞込み。
順位: 完全ID→完全修飾symbol/instance path→basename/識別子完全一致→prefix→全文→部分一致。同順位はpath、位置、IDの安定順。cursorで続きを取得。AI意味検索は別モード。日本語検索正規化と原文offsetを対応づける。RTL識別子は既定case-sensitive。検索文字列をSQL/Tcl/shellとして実行しない。
ペイン内検索は表示文書限定。全体検索結果を選択すると該当の原文範囲へ移動し、比較モードを維持。検索ハイライトと関連付けハイライトを別表示する。

## 5. 逆引き
選択範囲との重複をinterval検索。完全一致、包含、部分重複を区別。子の精密な式を優先し、親alwaysやその他要求を一覧から消さない。1行内複数式を区別。直接linkと間接pathを別グループにし、visited、depth、node limit、cursorを管理。打切りや解析未完は明示。

## 6. 性能・受入
選択範囲のハイライトが1ファイルで5000件を超える場合、専用Web Workerで範囲の統合と区間索引を作る。画面側は同じ範囲の処理を再利用し、選択変更時は古いWorkerを終了する。原文表示と区間索引の結果は同期経路と同じ形式を使う。比較確認は `node tests/highlight_worker.mjs` で実行できる。
波形カーソルの移動では描画済み波形を再利用する。信号値は時刻順の変化列を二分探索して取得する。境界値の確認は `node tests/waveform_values.mjs` で実行できる。
原文の表示範囲では、紐付け位置とMarkdownの表示状態を並行取得する。スクロール先の原文と付随索引は上限付きで先読みする。大量の範囲が変わる場合は表示中の行のハイライトを比較し、変更行だけを更新する。
表示専用の範囲取得は `format=span4` で始点・終点の座標のみを転送する。リンクの根拠や移動先の取得には従来の詳細形式を使用する。合成2万範囲の測定では JSON が 3,157,789 byte から 317,816 byte、gzip が 180,073 byte から 96,511 byte になった。実データの圧縮率は内容に依存する。再測定は `python tests/span_wire_scale.py 20000` で行える。
大量範囲のWorker結果は統合済み座標をFloat64Arrayで転送し、表示時に必要な行だけを二分探索する。Nodeの合成10万範囲測定は処理全体211.82 ms、メイン側heapUsed増分67,192 byteだった。外部バッファとWorkerのメモリはこの値に含まれない。再測定は `node tests/highlight_worker_scale.mjs 100000` で行える。
ビューアーの範囲取得は `format=f64le` を使用する。1範囲をリトルエンディアンfloat64の4座標、32 byteで返し、Workerへバッファを移譲する。従来の詳細形式と `span4` JSONも利用できる。合成2万範囲のgzipはバイナリ74,806 byte、span4 JSON 96,511 byteだった。
既存索引10k要求/50kリンク/100万RTL行を基準。検索p95 250ms以内、選択→表示p95 150ms以内、10k行ソースopen p95 500ms以内を暫定目標。初回と増分索引、メモリ、ディスクは別測定。ローカルHTTPはgzipを許容するクライアントへ16 KiB以上の応答を圧縮レベル1で転送し、ブラウザー内のレコード形状は変えない。圧縮・未圧縮の転送量と展開後の応答同一性を確認する。ネットワークなし、環境を記録、30回以上測定。
IDX-AT-01 dirty treeと同一commitの内容差を区別。
IDX-AT-02 保存途中の混合snapshotを公開しない。
IDX-AT-03 旧版の原文と範囲が当時の内容に一致。
IDX-AT-04 増分と全再索引の結果一致。
IDX-AT-05 日本語/同名symbol/Windows path/複数範囲の検索精度。
IDX-AT-06 遅延応答やsnapshot破棄時の誤表示防止。
# レビュー候補検索の計測

`python tests/review_search_scale.py --traces 50000 --samples 30` で索引と検索を計測できる。
Windows 10、Python 3.10.9 の合成データで索引構築約452ms、初回検索約168ms、
同一検索のページ取得 p95 約0.024ms を記録した。
原文解析、HTTP、ブラウザ描画は計測対象外。状態別索引と検索結果はsnapshot単位で保持し、
検索結果キャッシュは件数と保持ID数に上限を設ける。
