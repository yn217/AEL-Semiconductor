# 28 大規模検索・増分索引・snapshot詳細仕様 v0.6

20のAPI/DB契約と18の規模別評価を補完する。MVPは単一project/profileの整合した索引と検索。増分最適化は後続段階へ分離可能。ただし誤った版表示はどの段階でも禁止。

## 1. snapshotの同一性
snapshot IDはproject ID、profile digest、対象ファイルの正規化相対パスと生バイトSHA-256、schema/parser/normalizer版を正規化して算出。Git commit、dirty状態、作成日時は表示メタデータとして保持する。列挙順や作成時刻だけで異なる内容IDを発行しない。改行を変更してハッシュを計算しない。
読み込み中に対象ファイルが変化した場合は再読込または作成中断。異なる時点の内容を混在させない。旧snapshotを開くときは当時の原文を使用し、現行ディスクのソースに旧行番号を適用しない。

## 2. 変更検出・依存
ファイル監視は通知欠落、rename、連続保存、一時ファイルを考慮。通知は最適化に限り、確定はmanifest比較。mtime/sizeだけで同一性を保証しない。debounceは250msを初期候補、連続変更時の最大待ち時間を設定。生成索引、個人設定、ignore対象は除外。完全再索引を常に提供。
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
既存索引10k要求/50kリンク/100万RTL行を基準。検索p95 250ms以内、選択→表示p95 150ms以内、10k行ソースopen p95 500ms以内を暫定目標。初回と増分索引、メモリ、ディスクは別測定。ネットワークなし、環境を記録、30回以上測定。
IDX-AT-01 dirty treeと同一commitの内容差を区別。
IDX-AT-02 保存途中の混合snapshotを公開しない。
IDX-AT-03 旧版の原文と範囲が当時の内容に一致。
IDX-AT-04 増分と全再索引の結果一致。
IDX-AT-05 日本語/同名symbol/Windows path/複数範囲の検索精度。
IDX-AT-06 遅延応答やsnapshot破棄時の誤表示防止。
