# AEL--Semiconductor

半導体チップ設計向けの設計意図・仕様・RTL・検証パタン・検証結果を結び付ける、ローカルファーストのトレーサビリティ基盤。

**最優先は Workbench の左右比較ビュー。** 仕様書の一文、SystemVerilog の該当式、UVM パタン、SVA、検証証跡を双方向にたどり、設計者が原文を見ながら判断できるようにする。

**ビューワーの実行形態はブラウザ版Webアプリケーションとする。** Chrome / Edge等でローカルサーバーにアクセスし、専用デスクトップGUIを必須にしない。

## 同期FIFOの比較ビューを試す（DEMO）

リポジトリのルートで `python serve.py` を実行し、Chrome または Edge で [ローカルの比較ビュー](http://127.0.0.1:8765/) を開く。Python 3.10 以上を使用し、初回は `python -m pip install -r requirements.txt` で依存を導入する。停止は端末で Ctrl+C。

1. 左の「Full受付禁止」（REQ-FIFO-003-A）を選び、「候補を表示・追従」を押す。中央で `wr_accept` の代入式、右で検証パターンの刺激と期待値を確認する。
2. 左の「原文」で仕様書の該当箇所を開く。右の「SVA ↗ L17」から対応するアサーションに移動する。
3. 「RTL 固定」を押し、別の要求を選んでも中央の表示が維持されることを確認する。行番号が色付きのコード行からは関連要求を逆引きできる。

4. 「検証表」で義務と期待値の対応を確認する。要求IDをクリックすると比較画面に戻る。
5. RTLの式をドラッグ選択し「関連付け」を開く。選択範囲と対応する要求がプレビューされる。保存には理由と確認が必要。保存したい場合は評価データを作業用にコピーしてから開く。

[同期FIFOの評価用データ](examples/sync_fifo/) は未承認の草案。仕様・RTLは読み取り専用。提案・レビューは対象プロジェクトの `.sael` に追記される。シミュレータは起動しない。

[起動・大容量処理の設計と測定方法](docs/34-workbench-runtime.md) に CLI、保存先、制限を記載。

[MVP 必須要件の確認表](docs/37-mvp-readiness.md) に実装箇所と受入確認の残事項を記載。

[同期FIFOの実RTLシミュレーション](docs/36-fifo-simulation.md) で、Verilatorによる実行と証跡の取り込みを再現できる。

AIによる仕様要求抽出、RTLリンク・検証パタン候補生成、checkpointと検証コードのTrace候補、RTLリンク独立反証、snapshot差分の影響レビューは任意機能。`provider-config.example.json` を複製してモデル設定を行い、APIキーは設定ファイルへ書かず環境変数に入れる。設定例では大規模RTLなどの文脈量が1 MiBを超えるタスクをAstraへ割り当てる。独立した検証パタン候補と通常サイズのタスクは、slice単位で入力上限に収まる仕事を別モデルへ優先委譲する。大きいsliceだけAstraに残し、全タスクを一方のモデルへ寄せない。すべてbounded sliceの引用をsnapshotの原文と照合する。候補保存やレビュー操作はWorkbenchで人が確認した場合に限り未承認draftとして保存する。独立レビューと変更影響レビューは助言のみで、承認や検証実行へ変換しない。外部モデルへ設計データを送る場合は、CLIで `--allow-external-send` とタスク単位の送信許可が必要。ルーターの容量上限はバイト単位で、実モデルのtoken上限に合わせて調整する。詳細は [AIハーネス仕様](docs/14-ai-harness.md)。

標準依存にはSystemVerilogのAST解析用pyslangを含む。RTLを8 MiB超のファイルで使う場合も、module等の単位ごとに分割して解析する。

## 仕様書 v0.8（組合せ検証・仕様漏れ探索）

| 文書 | 内容 |
|---|---|
| [01 製品・要求仕様](docs/01-product-requirements.md) | 対象、設計原則、機能、非対象 |
| [02 データモデル・トレース仕様](docs/02-trace-model.md) | ID、アンカー、関係、版管理、判定 |
| [03 Workbench UI/UX 詳細仕様](docs/03-workbench.md) | 左右比較、双方向ハイライト、検証表、レビュー操作、画面品質 |
| [04 実装アーキテクチャ](docs/04-architecture.md) | パーサ、CLI、API、MCP、セキュリティ |
| [05 検証・受入基準・ロードマップ](docs/05-acceptance.md) | FIFO実例、故障注入、性能、実装順序 |
| [06 Workbench ワイヤーフレーム](docs/06-viewer-wireframes.md) | 具体的な画面配置と操作例 |
| [07 Workbench 実装詳細](docs/07-workbench-interaction-detail.md) | 画面一覧、ペイン・タブ、双方向操作、画面品質、10受入基準 |
| [08 仕様書取り込み・仕様記述](docs/08-specification-authoring.md) | 正本、原文アンカー、要求の粒度、Import Wizard、版管理 |
| [09 検証パタン・検証計画](docs/09-verification-planning.md) | 16観点、検証義務、期待結果単位のリンクと証跡 |
| [10 関連付け解決・変更影響](docs/10-link-resolution-and-impact.md) | SV構文アンカー、変更影響、レビュー状態 |
| [11 MVP実装指示](docs/11-mvp-implementation-plan.md) | 18開発タスク、依存、API契約、fixture、開発ルール |
| [12 半導体専用仕様記述言語](docs/12-semiconductor-language.md) | 型、回路モデル、式、時間、単位、構成 |
| [13 SV/UVM/SVA解析](docs/13-sv-ingestion-contract.md) | 解析段階、原文span、構文/シンボル/階層、技術スパイク |
| [14 AIハーネス](docs/14-ai-harness.md) | 自動関連付け、検証義務キュー、独立レビュー、MCP |
| [15 IP別検証観点](docs/15-hardware-verification-library.md) | FIFO、CDC、Arbiter、AXI、Cache、NoC、DMA |
| [16 既存文書取り込み](docs/16-document-import-and-viewer.md) | Excel/CSV、Word、PDFの原文比較とアンカー |
| [17 回路図・タイミング・差分ビュー](docs/17-diagram-timing-and-diff-viewer.md) | 双方向選択、元図維持、波形、旧新版比較 |
| [18 大規模SoC・チーム運用](docs/18-project-and-team-operation.md) | 複数IP、構成、Gitレビュー、CI、規模別試験 |
| [19 MVPスキーマ契約](docs/19-schema-contract.md) | データ型、参照、検査順序、正規フィールド、診断 |
| [20 API・索引DB・CLI](docs/20-api-index-cli-contract.md) | API応答、snapshot、SQLite、コマンド、終了コード |
| [21 Workbenchコンポーネント](docs/21-workbench-component-contract.md) | 画面部品、共通Viewer、状態管理、UI品質 |
| [22 評価fixture・テストオラクル](docs/22-fixture-test-oracles.md) | 同期FIFO、12パタン、サイクル期待値、12故障注入 |
| [23 Workbenchビジュアルデザイン](docs/23-workbench-visual-system.md) | デザイン基準、比較モード、レビュー操作、UX評価 |
| [24 検証網羅性アルゴリズム](docs/24-verification-completeness-algorithm.md) | 条件分割、分母、5指標、検証不足分類 |
| [25 設計制約・EDA結果](docs/25-eda-constraints-and-evidence.md) | SDC、STA、UPF、CDC/RDC、電力、面積、性能 |
| [26 AI精度評価・仕様作成レビュー](docs/26-evaluation-and-authoring-review.md) | 正解セット、precision/recall、仕様レビュー |
| [27 ブラウザ版Workbench](docs/27-browser-workbench-runtime.md) | ブラウザUI、ローカル起動、配布、セキュリティ、E2E |
| [28 大規模検索・索引](docs/28-search-and-snapshot-engine.md) | snapshot整合性、増分索引、検索、逆引き |
| [29 ブラウザ比較作業シナリオ](docs/29-browser-comparison-workflows.md) | 実fixture IDによる左右比較、候補、複数範囲、履歴 |
| [30 関連付けレビュー・差分画面](docs/30-link-review-and-diff-detail.md) | リンク作成、複数範囲、承認、変更影響 |
| [31 複雑IP評価fixture](docs/31-evaluation-ip-fixtures.md) | 非同期FIFO、AXI Write Arbiter、L2 MSHR、NoC Credit |
| [32 ブラウザ導入・運用](docs/32-installation-and-operations.md) | Windows/Linux導入、起動停止、障害復旧 |
| [33 組合せ検証・仕様漏れ探索](docs/33-decision-table-workbench.md) | 真理値表、期待値の欠落/競合、検証不足、セル単位の根拠 |
| [35 受入証跡の確認](docs/35-acceptance-audit.md) | 受入IDと試験参照、選択実行、未確認事項 |
| [38 技術スパイク](docs/38-technology-spike.md) | DEV-001 の選択と Windows/Linux 確認結果 |

01〜06は基本仕様、07〜11は詳細化したMVP仕様、12〜18は言語・解析・AI・文書・連携・運用の追加仕様。19〜22はMVP実装契約、23〜26は画面品質・検証計画・EDA連携・評価の追加仕様。27はブラウザ実行形態の必須仕様、28は検索・索引詳細。29〜32は比較操作・レビュー・評価IP・運用の詳細仕様。MVPの範囲は11、後続機能は各文書の段階定義に従う。データ形式は19とschemasを旧例より優先する。画面の詳細は07を優先し、検証計画は09を参照。各文書は設計提案であり、実装済みの機能ではない。MUST は受入必須、SHOULD は推奨。数値目標はプロトタイプ計測で見直す。

## 機械可読契約・開発資料

| ファイル | 内容 |
|---|---|
| [project.schema.json](schemas/project.schema.json) | プロジェクト設定 |
| [record.schema.json](schemas/record.schema.json) | 10種類のMVPレコード |
| [openapi.json](api/openapi.json) | WorkbenchローカルAPI |
| [index-v1.sql](db/index-v1.sql) | SQLite索引DDL |
| [同期FIFO機能仕様](examples/sync_fifo/specs/fifo.md) | 評価用原文、受付条件表、サイクル定義 |
| [同期FIFOドラフト評価プロジェクト](examples/sync_fifo/README.md) | 参照RTL/SVA、12検証パタン、32 checkpoint/義務、実ファイルの候補トレース |
| [ブラウザE2Eシナリオ契約](tests/contracts/workbench-scenarios.json) | 10シナリオ、実fixture ID、未実行 |
| [非同期FIFO仕様](examples/async_fifo/specs/async_fifo.md) | M3評価用、2domain、Gray pointer、reset |
| [AXI Write Arbiter仕様](examples/axi_write_arbiter/specs/axi_write_arbiter.md) | M3評価用、AW/W/B、owner保持 |
| [L2 MSHR仕様](examples/l2_mshr/specs/l2_mshr.md) | M5評価用、同一line merge、資源競合 |
| [NoC Credit仕様](examples/noc_credit/specs/noc_credit.md) | M5評価用、VC credit、packet lock |
| [AGENTS.md](AGENTS.md) | Codex/Claude等への実装ルール |

契約全体の受入は進行中。同期FIFOのRTLシミュレーション手順と実行証跡の取り込みは [36](docs/36-fifo-simulation.md) を参照。追加の4 IPは機能仕様ドラフトの段階。

## GUIプロトタイプ

[デザイン方針と組合せ検証HTML](docs/mockups/README.md) — 発光なしのUIと決定表の試作。製品実装ではない。

## 方針

- 元の仕様書・RTL・検証コードを維持し、別管理の型付きトレース情報で関連付ける。
- 関連付けの有無と機能的な正しさ、実行結果を別軸で管理する。
- AIの推定は候補に留め、人によるレビューと決定論的チェックを分ける。
- 既存の回路図・タイミングチャートツールとは共通IDで連携する。置き換えない。
- [AEL](https://ael.sh/) の設計意図とコードを結び付ける考え方を参考にする独立設計案。現時点で本家との互換・派生関係を主張しない。

CLI仮称: `sael`。実装言語、ライセンス、AEL互換性の最終判断は別途レビューする。
