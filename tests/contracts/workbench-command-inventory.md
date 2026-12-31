# Workbench コマンド一覧 (移設先・対象・活性条件)

tests/contracts/workbench-command-inventory.json と viewer/app/index.html から `python tests/workbench_command_inventory.py` で生成。手で編集しない。

| キー | ラベル | 種別 | 面 | 移設先 | 対象 | 活性条件 | 初期状態 |
|---|---|---|---|---|---|---|---|
| workflow-navigator-open | 作業ナビ | static | work-tabs | work-tabs | 現在のプロジェクトの作業ナビ | ワークフローの初期化後に有効(app.js bindLazyButton) | disabled |
| fresh | 新版を開く | static | header | header | 索引・ビュー全体(新版/再接続/索引停止) | 既定は非表示。新版あり・索引の問題・索引作成中・キャンセル後・接続断のとき表示(app.js 5531/5537, bootstrap.js) | hidden |
| index-preview-open | 原文を比較 | static | header | header | 索引の原文プレビュー | 常時表示(app.js 322 で hidden=false) | enabled |
| project-open | プロジェクト | static | global-menu | menu:ファイル | プロジェクト設定全体 | HTML既定で常時有効 | enabled |
| theme | ☼ ライト | static | global-menu | menu:表示 | 画面全体のライト/ダーク | HTML既定で常時有効 | enabled |
| decision-preview-open | 決定表 | static | global-menu | menu:仕様漏れ探索 | 決定表(読取プレビュー) | snapshot.decisionPreview がある場合のみ表示(app.js 1838) | hidden |
| interaction-preview-open | 動作組合せ | static | global-menu | menu:仕様漏れ探索 | 動作組合せ・時系列(読取プレビュー) | snapshot.interactionPreview がある場合のみ表示(app.js 1813) | hidden |
| diff-open | 版を比較・影響を確認 | static | global-menu | menu:変更レビュー | 原文の版比較と影響確認 | HTML既定で常時有効 | enabled |
| export-open | レビュー出力 | static | global-menu | menu:変更レビュー | レビュー出力(現在のプロジェクト) | HTML既定で常時有効 | enabled |
| ai-open | AI候補を探す | static | global-menu | menu:ツール | AI候補探索(候補のみ。承認ではない) | HTML既定で常時有効。外部送信の可否は既定無効の設定側で制御 | enabled |
| connection-retry | 接続を確認 | static | connection-warning | connection-warning | Core接続/新版の再確認 | 接続警告帯が表示されている間のみ到達可(app.js 5492 warning.hidden=mode==='online') | enabled |
| mode-spec | 仕様確認 | static | work-tabs | work-tabs | 作業モード:仕様とRTLの比較 | HTML既定で常時有効。選択中は aria-selected=true | enabled |
| mode-verification | 検証パタン確認 | static | work-tabs | work-tabs | 作業モード:検証パタン確認 | HTML既定で常時有効 | enabled |
| mode-results | 検証結果 | static | work-tabs | work-tabs | 作業モード:検証結果(実行証跡) | HTML既定で常時有効 | enabled |
| back | ← | static | work-commands | group:移動 | 閲覧履歴(現在の要求) | 履歴先頭では無効(app.js 1564) | enabled |
| next | → | static | work-commands | group:移動 | 閲覧履歴(現在の要求) | 履歴末尾では無効(app.js 1565) | enabled |
| focus-spec | 仕様へ | static | work-commands | group:移動 | 左ペイン(仕様原文)へのフォーカス | HTML既定で常時有効(Ctrl+Alt+1) | enabled |
| focus-right | 比較へ | static | work-commands | group:移動 | 右ペイン(比較対象)へのフォーカス | HTML既定で常時有効(Ctrl+Alt+2) | enabled |
| navigator-toggle | ナビ | static | work-commands | group:移動 | ワークスペースナビの開閉 | HTML既定で常時有効 | enabled |
| split-orientation | 上下分割 | static | work-commands | group:比較 | 左右ペインの分割方向 | HTML既定で常時有効。3ペイン中は解除して切替(app.js 5286) | enabled |
| swap | ⇄ 交換 | static | work-commands | group:比較 | 左右ペインの位置交換(現在の比較) | HTML既定で常時有効 | enabled |
| follow | 承認リンクを追従 | static | work-commands | group:関連付け | 承認済みリンクの追従(選択中の要求) | HTML既定で常時有効。ON/OFF は aria-pressed | enabled |
| link-lines | 関連線 | static | work-commands | group:関連付け | 左右ペイン間の関連線の表示 | HTML既定で常時有効 | enabled |
| anchor-scroll-sync | アンカー同期スクロール | static | work-commands | group:関連付け | アンカー同期スクロール(左右ペインの対応アンカー) | 既定は無効。左右に対応アンカーの組があるときのみ有効(anchor-scroll-sync.mjs 141) | disabled |
| review-open | 関連付け | static | work-commands | group:レビュー | 関連付けレビュー(選択中の要求) | 要求の関連取得中(windowed 読込中)は無効(app.js 1722/1727/4697) | enabled |
| relation-map | 関連マップ | static | work-commands | menu:その他の操作 | 関連マップ(選択中の要求) | HTML既定で常時有効 | enabled |
| candidate-preview | 候補を表示 | static | work-commands | menu:その他の操作 | 未承認のRTL・検証コード候補の比較表示 | 右ペインがRTLで候補があるときのみ表示(app.js 3903/3997/4061) | hidden |
| data-pick | 要求を選ぶ | static | work-guide | work-guide | 対象の要求の選択 | HTML既定で常時有効 | enabled |
| pattern-catalog-open | パタン一覧 | static | work-guide | work-guide | 検証パタン一覧(選択中の要求を所有者に指定) | HTML既定で常時有効 | enabled |
| data-resume | 前回の続き | static | work-guide | work-guide | 前回の作業位置の再開 | 保存済みの前回位置があり、直接リンク(req)でないときのみ表示(work-guide.mjs 65) | hidden |
| data-next | 関連 RTL を確認 | static | work-guide | work-guide | 選択中の要求の次の操作 | 要求が選択されるまで無効(work-guide.mjs 106) | disabled |
| three-pane | 仕様・RTL・検証 3ペイン | static | work-guide | work-guide | 仕様・RTL・検証の3ペイン表示 | HTML既定で常時有効。実際の表示はワークスペース幅に依存 | enabled |
| nav-collapse | 関連バーを折り畳む | static | relation-bar | relation-bar | 関連バーの折り畳み | HTML既定で常時有効 | enabled |
| data-pane=spec | 仕様のみ | static | pane-switch | pane-switch | 表示ペイン(狭幅で左ペイン) | HTML既定で常時有効 | enabled |
| data-pane=right | 比較対象のみ | static | pane-switch | pane-switch | 表示ペイン(狭幅で右ペイン) | HTML既定で常時有効 | enabled |
| mobile-split | 両方を表示 | static | pane-switch | pane-switch | 狭幅での比較(左右同時)表示 | HTML既定で常時有効 | enabled |
| mobile-scroll | 左右を横スクロール | static | pane-switch | pane-switch | 狭幅の比較で左右ペインを横スクロール | 狭幅での比較(左右同時)表示が有効なときのみ表示(app.js 6168) | hidden |
| mobile-orientation | 上下分割 | static | pane-switch | pane-switch | 狭幅での分割方向 | 狭幅の比較表示が有効なときのみ表示(app.js 5051) | hidden |
| data-search-pane=spec | 検索 | static | pane-commands | pane-commands | 左ペインに表示中の原文の検索 | 原文(または文書タブ)が表示されているときのみ有効。検証パタン表示中は非表示(app.js 3789/4098) | disabled |
| source-format | Markdown 原文 | static | pane-commands | menu:仕様の表示 | 左ペインの仕様(Markdown原文/整形の切替) | 原文表示中のみ表示。検証パタン表示・RTL追従・非仕様タブでは非表示(app.js 3784/3795/3852) | enabled |
| source | 要求一覧 | static | pane-commands | menu:仕様の表示 | 左ペインの要求一覧表示 | 左ペインが検証パタン表示のときは非表示(app.js 3790) | enabled |
| left-pattern | 検証パタン | static | pane-commands | menu:仕様の表示 | 左ペインの検証パタン表示への切替 | HTML既定で常時有効。ON/OFF は aria-pressed | enabled |
| manual-requirement | 選択を要求化 | static | pane-commands | menu:仕様の表示 | 選択範囲の要求化(手動要求) | 左ペインが仕様タブで原文を表示中のときのみ表示(app.js 3802) | hidden |
| data-search-pane=right | 検索 | static | pane-commands | pane-commands | 右ペインに表示中の原文の検索 | 検索対象になる原文が右ペインにあるときのみ有効(app.js 4100) | disabled |
| pin | RTL 固定 | static | pane-commands | pane-commands | 右ペインのRTL固定(現在のRTL) | 右ペインがRTLのときのみ表示(app.js 4104) | enabled |
| compare-pattern-toggle | パタン併記 | static | pane-commands | menu:比較の補助 | 右ペインのRTLへの検証パタン併記 | HTML既定で常時有効。ON/OFF は aria-pressed | enabled |
| aux-toggle | 階層・接続情報を展開 | static | pane-commands | menu:比較の補助 | 階層・接続情報の展開 | HTML既定で常時有効。ON/OFF は aria-pressed | enabled |
| sv-outline-open | 設計単位 | static | pane-commands | menu:比較の補助 | RTLの設計単位一覧 | 右ペインがRTLのときのみ表示(app.js 3965) | hidden |
| code-minimap-toggle | ミニマップ | static | pane-commands | menu:比較の補助 | RTLのミニマップ | 右ペインがRTLのときのみ表示(app.js 3967) | hidden |
| sv-fold-enable | RTL 折り畳み | static | pane-commands | menu:比較の補助 | RTLの折り畳み | 右ペインがRTLのときのみ表示(app.js 3966) | hidden |
| sva-structure | SVA 構造 | static | pane-commands | menu:比較の補助 | SVAの構造表示 | 右ペインがSVAのときのみ表示(app.js 3964) | hidden |
| spec-trace-open | 要求からRTL候補 | static | pane-header | pane-header | 選択中の要求からRTL候補を探す | 右ペインがRTLのときのみ表示。要求未選択なら実行せず状態表示のみ(app.js 5398/5403) | hidden |
| open-related-patterns | 要求の検証パタン | static | pane-header | pane-header | 選択中の要求の検証パタン | 右ペインがRTLで文書タブが無く、関連パタンが1件以上あるときのみ表示(app.js 3962) | hidden |
| pattern-back | ← 選択中パタン | static | pane-header | pane-header | 選択中のパタンへ戻る | 右ペインがSVAでパタンが選択されているときのみ表示(app.js 3961) | hidden |
| data-related-step=-1 | ‹ 前の関連範囲 | static | related-stepper | related-stepper | 関連範囲の前へ(Shift+F8) | 関連範囲のステッパーが表示されているときのみ到達可(app.js 3676 付近) | enabled |
| data-related-step=1 | 次の関連範囲 › | static | related-stepper | related-stepper | 関連範囲の次へ(F8) | 関連範囲のステッパーが表示されているときのみ到達可(app.js 3676 付近) | enabled |
| data-trace-graph-toggle | 関係グラフを開く | static | dock | dock | 関係グラフの開閉 | HTML既定で常時有効(app.js 827 付近) | enabled |
| data-trace-toggle | 確認ドックを開く | static | dock | dock | 確認ドックの開閉 | HTML既定で常時有効(trace-dock.mjs 160) | enabled |
| dock-links-tab | 関連箇所 | static | dock | dock | 確認ドックの関連箇所タブ | ドックを開いているときのみ到達可 | enabled |
| dock-evidence-tab | 実行証跡 | static | dock | dock | 確認ドックの実行証跡タブ | ドックを開いているときのみ到達可 | enabled |
| text:検索 | 検索 | static | dock | dock | 関連箇所の検索(ドック内の関連付け一覧) | ドックの関連箇所タブを開いているときのみ到達可 | enabled |
| data-trace-clear | 解除 | static | dock | dock | 関連箇所検索の解除 | ドックの関連箇所タブを開いているときのみ到達可 | enabled |
| data-trace-prev | 前へ | static | dock | dock | 関連箇所一覧の前ページ | 先頭ページでは無効(trace-dock.mjs 96/127) | enabled |
| data-trace-next | 次へ | static | dock | dock | 関連箇所一覧の次ページ | 最終ページでは無効(trace-dock.mjs 96/127) | enabled |
| flow-specification | 仕様 | static | engineering-categories | engineering-categories | 仕様 | 工程分類の利用可否に従う | disabled |
| flow-design | 設計 | static | engineering-categories | engineering-categories | 設計 | 工程分類の利用可否に従う | disabled |
| flow-verification | 検証 | static | engineering-categories | engineering-categories | 検証 | 工程分類の利用可否に従う | disabled |
| flow-review | レビュー | static | engineering-categories | engineering-categories | レビュー | 工程分類の利用可否に従う | disabled |
| compact-layout-hint | 狭幅のため上下分割に切替 | static | pane-switch | pane-switch | 狭幅のため上下分割に切替 | 対象範囲または画面幅に応じて利用 | hidden |
| data-range-prev | 前の範囲 | static | dock | dock | 前の範囲 | 対象範囲または画面幅に応じて利用 | enabled |
| data-range-open | 表示 | static | dock | dock | 表示 | 対象範囲または画面幅に応じて利用 | enabled |
| data-range-next | 次の範囲 | static | dock | dock | 次の範囲 | 対象範囲または画面幅に応じて利用 | enabled |
| verification-plan-open | 検証計画 | dynamic | global-menu | menu:検証設計 | 検証計画(検証設計) | 常時表示(hidden制御なし) | runtime |
| source-inventory-open | 原文棚卸し | dynamic | global-menu | menu:仕様漏れ探索 | 仕様原文の棚卸し | 仕様成果物(artifactKind=spec)が1件以上あるときのみ表示(app.js 1832) | runtime |
| text:構成差分 | 構成差分 | dynamic | global-menu | menu:ファイル | 構成契約の差分 | 常時表示(hidden制御なし) | runtime |
| text:索引・契約診断 | 索引・契約診断 | dynamic | global-menu | menu:ファイル | 索引・契約の診断 | 常時表示(hidden制御なし) | runtime |
| matrix-open | 検証表 | dynamic | global-menu | menu:検証資料 | 検証表(トレーサビリティ行列) | 常時表示(hidden制御なし) | runtime |
| timing-chart-open | Timing Chart | dynamic | global-menu | menu:検証資料 | タイミングチャート | 常時表示。対象成果物が無い場合の扱いは開いたダイアログ側 | runtime |
| waveform-open | 波形 VCD | dynamic | global-menu | menu:検証資料 | VCD波形 | 常時表示。対象成果物が無い場合の扱いは開いたダイアログ側 | runtime |
| text:EDA 制約 | EDA 制約 | dynamic | global-menu | menu:検証資料 | EDA制約の比較 | 常時表示。対象成果物が無い場合の扱いは開いたダイアログ側 | runtime |
| uvm-structure-open | UVM 構造 | dynamic | global-menu | menu:検証資料 | UVM構造 | 常時表示。対象成果物が無い場合の扱いは開いたダイアログ側 | runtime |
| diagram-open | 回路図 | dynamic | global-menu | menu:検証資料 | 回路図(diagram成果物) | 常時表示。対象成果物が無い場合の扱いは開いたダイアログ側 | runtime |
| inspector-toggle | Inspector | dynamic | work-commands | group:移動 | Inspector(選択中の関連情報)の開閉 | 常時表示(hidden制御なし) | runtime |
| ai-dock-toggle | AI判断 | dynamic | work-commands | group:移動 | AI判断ドックの開閉(候補のみ。承認ではない) | 常時表示(hidden制御なし) | runtime |
| trace-list-toggle | 省略された関連を一覧で確認 | dynamic | work-commands | group:移動 | 省略された関連箇所の一覧 | 関連線が省略されたとき(sael:trace-overflow)のみ表示(app.js 3557/3559) | runtime |
| definition-open | 定義へ | dynamic | pane-commands | menu:比較の補助 | RTL本文または関連行の定義選択(Alt+Enter) | 右ペイン(または手動文書)がRTLのときのみ表示(app.js 3968) | runtime |
| spec-selection | 仕様範囲の関連 | dynamic | pane-commands | menu:仕様の表示 | 仕様本文・表セルの選択範囲の関連 | source-format が表示されているときのみ表示(app.js 5640) | runtime |
| data-source-selection-action | 選択範囲の関連 | dynamic | pane-header | pane-header | RTL・SVA・テストコードの選択範囲の関連アンカー | 常時表示(hidden制御なし)。押下時に直前の右ペイン選択範囲を取得(onpointerdown で記録、app.js 6835-6845) | runtime |
| text:候補表示を終了 | 候補表示を終了 | dynamic | pane-header | pane-header | 左ペインのRTL候補表示 | 左ペインでRTL候補を表示しているときのみ表示(app.js 3673) | runtime |
| text:関連仕様ファイル | 関連仕様ファイル | dynamic | pane-body | pane-body | 左ペインの関連仕様ファイル一覧 | 左ペインが原文表示で文書タブが無く、RTL追従・検証パタン表示でないときのみ表示(app.js 3796) | runtime |
| text:データパス数値 | データパス数値 | dynamic | global-menu | menu:ファイル | データパス数値契約 | 常時表示(hidden制御なし) | runtime |
| text:FSM | FSM | dynamic | global-menu | menu:ファイル | FSM契約 | 常時表示(hidden制御なし) | runtime |
| text:RAS | RAS | dynamic | global-menu | menu:ファイル | RAS契約 | 常時表示(hidden制御なし) | runtime |
| text:アドレス空間 | アドレス空間 | dynamic | global-menu | menu:ファイル | アドレス空間契約 | 常時表示(hidden制御なし) | runtime |
| text:クロックドメイン | クロックドメイン | dynamic | global-menu | menu:ファイル | クロック・リセットドメインの契約 | 常時表示(hidden制御なし) | runtime |
| text:コヒーレンシ | コヒーレンシ | dynamic | global-menu | menu:ファイル | コヒーレンシ契約 | 常時表示(hidden制御なし) | runtime |
| text:Transactionタイムライン | Transactionタイムライン | dynamic | global-menu | menu:ファイル | Transactionタイムライン | 常時表示(hidden制御なし) | runtime |
| uvm-environment-open | UVM環境 | dynamic | global-menu | menu:ファイル | UVM環境の構成 | UVM/testのSystemVerilog成果物(.sv/.svh)があるときのみ表示(app.js 721-724) | runtime |
| text:Code Coverage | Code Coverage | dynamic | global-menu | menu:ファイル | コードカバレッジ | RTL成果物があるときのみ表示(app.js 735-737) | runtime |
| text:Code Viewer | Code Viewer | dynamic | global-menu | menu:ファイル | コードビューア(RTL/UVM/test/SVA) | RTL・UVM・test・SVA成果物があるときのみ表示(app.js 747-749) | runtime |
| formal-verification-open | Formal Verification | dynamic | global-menu | menu:ファイル | 形式検証 | 常時表示(hidden制御なし) | runtime |
| text:検証除外 | 検証除外 | dynamic | global-menu | menu:ファイル | 検証除外(waiver) | 常時表示(hidden制御なし) | runtime |
| text:SoC評価 | SoC評価 | dynamic | global-menu | menu:ファイル | SoC評価 | 常時表示(hidden制御なし) | runtime |
| text:レジスタマップ | レジスタマップ | dynamic | global-menu | menu:ファイル | レジスタマップ契約 | 常時表示(hidden制御なし) | runtime |
| text:性能契約 | 性能契約 | dynamic | global-menu | menu:ファイル | 性能契約 | 常時表示(hidden制御なし) | runtime |
| text:Chiplet契約 | Chiplet契約 | dynamic | global-menu | menu:ファイル | Chiplet契約 | 常時表示(hidden制御なし) | runtime |
| failure-analysis-open | FAIL原因解析 | dynamic | global-menu | menu:ファイル | FAIL原因解析 | 常時表示(hidden制御なし) | runtime |
| text:Arbitration契約 | Arbitration契約 | dynamic | global-menu | menu:仕様漏れ探索 | Arbitration契約 | 仕様成果物(artifactKind=spec)が1件以上あるときのみ表示(app.js 2524) | runtime |
| text:DFT契約 | DFT契約 | dynamic | global-menu | menu:仕様漏れ探索 | DFT契約 | 常時表示(hidden制御なし) | runtime |
| text:検証パタン判定 | 検証パタン判定 | dynamic | global-menu | menu:仕様漏れ探索 | 検証パタン判定 | 常時表示(hidden制御なし) | runtime |
| text:参照モデル独立性 | 参照モデル独立性 | dynamic | global-menu | menu:仕様漏れ探索 | 参照モデル独立性 | 常時表示(hidden制御なし) | runtime |
| hwfw-consistency-open | HW/FW レジスタ照合 | dynamic | global-menu | menu:ツール | HW/FW レジスタ照合の契約 | 常時表示(hidden制御なし) | runtime |
| wait-cycles-open | 待ち依存・循環 | dynamic | global-menu | menu:ツール | 待ち依存・循環の契約 | 常時表示(hidden制御なし) | runtime |
| text:仕様レビュー | 仕様レビュー | dynamic | global-menu | menu:ファイル | 仕様レビュー(選択中の要求) | 常時表示(hidden制御なし) | runtime |
| rtl-semantic-review-open | RTL 意味レビュー | dynamic | global-menu | menu:ファイル | RTL意味レビュー(選択中の要求) | 常時表示(hidden制御なし) | runtime |
| text:形式検証 | 形式検証 | dynamic | global-menu | menu:仕様漏れ探索 | 形式検証 | 常時表示(hidden制御なし) | runtime |
| regression-management-open | 回帰管理 | dynamic | global-menu | menu:仕様漏れ探索 | 回帰管理 | 常時表示(hidden制御なし) | runtime |
| text:検証 Sign-off | 検証 Sign-off | dynamic | global-menu | menu:仕様漏れ探索 | 検証 Sign-off | 常時表示(hidden制御なし) | runtime |
| text:検証パタン作成 | 検証パタン作成 | dynamic | global-menu | menu:仕様漏れ探索 | 検証パタン作成(パタン編集) | 常時表示(hidden制御なし) | runtime |
| text:仕様書作成エディタ | 仕様書作成エディタ | dynamic | global-menu | menu:仕様漏れ探索 | 仕様書作成エディタ | 常時表示(hidden制御なし) | runtime |
| review-thread-toggle | レビューコメント | dynamic | global-menu | menu:仕様漏れ探索 | レビューコメント(選択中の要求) | 常時表示(hidden制御なし) | runtime |
| ai-generation-toggle | AI検証項目 | dynamic | global-menu | menu:仕様漏れ探索 | AI検証項目の表示(生成候補。承認ではない) | 常時表示(hidden制御なし) | runtime |
| specification-inventory-open | 仕様書取り込み台帳 | dynamic | global-menu | menu:仕様漏れ探索 | 仕様書取り込み台帳 | 常時表示(hidden制御なし) | runtime |
| source-coverage-open | 原文カバレッジ | dynamic | global-menu | menu:仕様漏れ探索 | 原文カバレッジ | 常時表示(hidden制御なし) | runtime |
| source-identity-open | 原文版間対応 | dynamic | global-menu | menu:変更レビュー | 原文版間対応 | 常時表示(hidden制御なし) | runtime |
| source-perspective-open | 抽出観点 | dynamic | global-menu | menu:仕様漏れ探索 | 抽出観点 | 常時表示(hidden制御なし) | runtime |
| ip-perspective-open | IP別観点 | dynamic | global-menu | menu:仕様漏れ探索 | IP別観点 | 常時表示(hidden制御なし) | runtime |
| atomic-review-open | 原子要求レビュー | dynamic | global-menu | menu:仕様漏れ探索 | 原子要求レビュー | 常時表示(hidden制御なし) | runtime |
| text:要求出自 | 要求出自 | dynamic | global-menu | menu:仕様漏れ探索 | 要求出自 | 常時表示(hidden制御なし) | runtime |
| ai-planner-open | AIタスク計画 | dynamic | global-menu | menu:仕様漏れ探索 | AIタスク計画(候補のみ。承認ではない) | 常時表示(hidden制御なし) | runtime |
| coverage-dashboard-open | 網羅性ダッシュボード | dynamic | global-menu | menu:仕様漏れ探索 | 網羅性ダッシュボード | 常時表示(hidden制御なし) | runtime |
| source-map-open | 原文 Coverage Map | dynamic | global-menu | menu:仕様漏れ探索 | 原文 Coverage Map | 常時表示(hidden制御なし) | runtime |
| human-review-open | 人間レビュー | dynamic | global-menu | menu:仕様漏れ探索 | 人間レビュー | 常時表示(hidden制御なし) | runtime |
| text:工程別ツール | 工程別ツール | dynamic | work-tabs | work-tabs | 工程別ツール(選択中の要求を文脈として渡す) | 常時表示(hidden制御なし) | runtime |
| text:作業対象と根拠 | 作業対象と根拠 | dynamic | work-tabs | work-tabs | 作業対象と根拠(選択中の要求の根拠をダイアログで表示) | 常時表示(hidden制御なし)。要求が選択されていない場合は内容が空 | runtime |
| text:比較根拠 | 比較根拠 | dynamic | work-tabs | work-tabs | 比較根拠(操作内容は本台帳の範囲外で未確認) | 常時表示(hidden制御なし) | runtime |
| text:成果物逆引き | 成果物逆引き | dynamic | work-commands | group:移動 | 成果物逆引き(現在の版の対象から関連要求を検索) | 常時表示(hidden制御なし)。対象の有無による無効化は部品側(未確認) | runtime |
| text:要求の関連成果物 | 要求の関連成果物 | dynamic | work-commands | group:移動 | 要求の関連成果物(選択中の要求から成果物を検索) | 常時表示(hidden制御なし)。要求の有無による無効化は部品側(未確認) | runtime |
| text:プロファイル階層 | プロファイル階層 | dynamic | pane-commands | menu:比較の補助 | プロファイル階層(トップモジュール一覧) | プロファイルにトップモジュールがあるときのみ表示(app.js 579) | runtime |
| verification-sources-open | 検証実装の根拠 | dynamic | global-menu | menu:検証設計 | 検証実装の根拠(選択中のパタン・チェックポイントの実装根拠) | 常時表示(hidden制御なし)。選択が無い場合の扱いは開いたダイアログ側(未確認) | runtime |
| text:検索を開く | 検索を開く | dynamic | global-menu | menu:ツール | 全体検索(クイック検索を全範囲で開く) | 常時表示(hidden制御なし) | runtime |
| text:コマンドパレット | コマンドパレット | dynamic | global-menu | menu:ツール | コマンド検索(クイック検索をコマンドのみで開く) | 常時表示(hidden制御なし) | runtime |
| text:前件カバレッジ | 前件カバレッジ | dynamic | header | header | SVA前件カバレッジ(前件のサンプリング回数。証明・機能カバレッジ率ではない) | coverage成果物(.json、2000行以下)があるときのみ表示(antecedent-coverage.mjs 20-22) | runtime |
| text:割込み契約 | 割込み契約 | dynamic | global-menu | menu:ファイル | 割込み契約 | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| text:電力契約 | 電力契約 | dynamic | global-menu | menu:ファイル | 電力契約 | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| text:Transaction Ordering | Transaction Ordering | dynamic | global-menu | menu:ファイル | Transaction Ordering | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| text:AI仕様書レビュー | AI仕様書レビュー | dynamic | global-menu | menu:ファイル | AI仕様書レビュー | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| text:GUI 受入・移行 | GUI 受入・移行 | dynamic | global-menu | menu:仕様漏れ探索 | GUI 受入・移行 | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| text:設計判断 | 設計判断 | dynamic | global-menu | menu:仕様漏れ探索 | 設計判断 | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| text:信号有効条件 | 信号有効条件 | dynamic | global-menu | menu:仕様漏れ探索 | 信号有効条件 | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| text:資源所有権 | 資源所有権 | dynamic | global-menu | menu:仕様漏れ探索 | 資源所有権 | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| text:Transaction 履歴 | Transaction 履歴 | dynamic | global-menu | menu:仕様漏れ探索 | Transaction 履歴 | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| text:背圧経路 | 背圧経路 | dynamic | global-menu | menu:仕様漏れ探索 | 背圧経路 | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| text:ビット対応 | ビット対応 | dynamic | global-menu | menu:仕様漏れ探索 | ビット対応 | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| text:IP互換性 | IP互換性 | dynamic | global-menu | menu:仕様漏れ探索 | IP互換性 | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| text:物理測定照合 | 物理測定照合 | dynamic | global-menu | menu:仕様漏れ探索 | 物理測定照合 | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| eco-review-open | ECO再検証 | dynamic | global-menu | menu:仕様漏れ探索 | ECO再検証 | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| text:性能比較 | 性能比較 | dynamic | global-menu | menu:仕様漏れ探索 | 性能比較 | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| text:不具合回帰 | 不具合回帰 | dynamic | global-menu | menu:仕様漏れ探索 | 不具合回帰 | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| text:設計解析候補 | 設計解析候補 | dynamic | global-menu | menu:仕様漏れ探索 | 設計解析候補 | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| verification-equivalence-toggle | 検証パタン同値判定 | dynamic | global-menu | menu:仕様漏れ探索 | 検証パタン同値判定 | メニューから起動。対象の利用可否は起動先で確認。 | runtime |
| data-mp-action=back | 戻る | dynamic | work-commands | menu:ペイン操作 | 戻る | ペイン操作メニュー。履歴・レイアウトに応じて活性化 | runtime |
| data-mp-action=forward | 進む | dynamic | work-commands | menu:ペイン操作 | 進む | ペイン操作メニュー。履歴・レイアウトに応じて活性化 | runtime |
| data-mp-action=swap | 左右交換 | dynamic | work-commands | menu:ペイン操作 | 左右交換 | ペイン操作メニュー。履歴・レイアウトに応じて活性化 | runtime |
| data-mp-action=three | 3ペイン | dynamic | work-commands | menu:ペイン操作 | 3ペイン | ペイン操作メニュー。履歴・レイアウトに応じて活性化 | runtime |
| data-mp-action=restore | 元のレイアウトに戻す | dynamic | work-commands | menu:ペイン操作 | 元のレイアウトに戻す | ペイン操作メニュー。履歴・レイアウトに応じて活性化 | runtime |
| data-mp-action=pin | 固定 | dynamic | work-commands | menu:ペイン操作 | 対象ペインの固定 | 対象ペインの表示・利用可否に従う | runtime |
| data-mp-action=follow | Follow | dynamic | work-commands | menu:ペイン操作 | 対象ペインのFollow | 対象ペインの表示・利用可否に従う | runtime |
| data-mp-action=maximize | data-mp-action=maximize | dynamic | work-commands | menu:ペイン操作 | 対象ペインの最大化 | 対象ペインの表示・利用可否に従う | runtime |
| text:信号・データフロー追跡 | 信号・データフロー追跡 | dynamic | pane-commands | menu:比較の補助 | 信号・データフロー追跡 | 比較の補助メニューから起動 | runtime |
| text:図・波形・MCP | 図・波形・MCP | dynamic | work-tabs | work-tabs | 図・波形・MCP | 作業タブから起動 | runtime |
| text:診断と機密情報 | 診断と機密情報 | dynamic | work-tabs | work-tabs | 診断と機密情報 | 作業タブから起動 | runtime |
| data-max-pane=spec | data-max-pane=spec | dynamic | pane-header | pane-header | spec ペイン最大化 | ペイン見出しから起動 | runtime |
| data-max-pane=right | data-max-pane=right | dynamic | pane-header | pane-header | right ペイン最大化 | ペイン見出しから起動 | runtime |
