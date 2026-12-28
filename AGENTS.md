# AEL--Semiconductor 開発エージェント向け規約

## 目的
docs/11 のMVPを実装する。最優先は仕様書とRTL・検証パタンの左右比較を実データで使える状態にすること。要求管理ダッシュボードやチャットUIだけを完成としない。ビューワーは標準ブラウザで動くWeb UIとする。Electron/WPF等の専用GUIを必須にしない。docs/27に従いローカルCore/APIから配信し、実ブラウザE2Eで検証する。

## 参照順
- specifications/INDEX.md と inventory/dir02-spec-moves.json: 機能別仕様と旧 docs パスの対応。承認状態と規範優先順位は維持する。
- README.md: 仕様索引、段階
- docs/01, 05, 11: 要求・受入・タスク
- docs/03, 07, 21: Workbenchの画面/操作/コンポーネント
- docs/19 + contracts/schemas/: MVPの正規データ契約（旧説明例より優先）
- docs/20 + contracts/api/openapi.json + contracts/db/index-v1.sql: API・CLI・索引
- docs/22 + examples/sync_fifo/specs/fifo.md: 評価回路の正本・期待値
- docs/27, 29, 30, 32 + tests/contracts/workbench-scenarios.json: ブラウザ実行・比較・レビュー・E2E契約（未実行）
- docs/33, 34 + tests/contracts/operation-combination-cases.json: 真理値表と動作組合せのM2追加要求（DEV-019/020）。同時、順序、重複、介入、3動作以上を区別。仕様の期待をRTLから補完しない。自動探索は後続。
- docs/12–18, 31: 主として後続仕様。MVPへ無断でスコープ追加しない。

## 実装・レビュー
作業開始時に対象DEV/要求/受入IDを特定。既存差分と関連仕様を確認。変更は小規模に分け、正常・異常・回帰試験を作る。仕様矛盾は報告し、勝手に正本を変更しない。仮データと実データを区別。AI候補、承認、検証実行を混同しない。ハードコードでハイライトやPASSを見せない。
RTL/仕様原文を非破壊。外部送信は既定無効。秘密情報、生成索引、個人UI設定、巨大ログはコミットしない。外部ライブラリは版/ライセンス/Windows対応を確認。
UI変更では実操作に基づくライト/ダークのスクリーンショット、左右ジャンプ、複数範囲、Follow、ピン、版競合を確認。生成画像の貼付を実装としない。
PRには実装範囲、対象ID、実行コマンド、結果、未達/制限、UI証跡を記載。テスト実行不能なら理由を明示。すべてのMUSTを満たすまでリリース完了としない。

## 再編後の構成（DIR-01〜08）
実装は `src/sael/`（CLI/サーバー/MCP。ルート直下の `sael.py` `serve.py` `sael_mcp.py` は互換ランチャー）、ビューワーは `viewer/` 配下の機能別ディレクトリ、契約は `contracts/`、参照オラクルは `tests/reference/`。新しいビューワーファイルは `viewer_paths.py` の `MOVED` に登録する。旧新パスは `inventory/` の記録と `python tools/dir08_path_map.py show <旧パス>` で確認し、手順は `inventory/MIGRATION-GUIDE.md`。変更後は `python tools/regression_suite.py` を実行し、`not-run` を合格と書かない。

## 最初の作業
DEV-001技術スパイク、DEV-002画面シェル、DEV-003同期FIFO fixtureを独立タスクとして開始可能。実装前にschema/OpenAPI/DDLの検証を行い、契約の不整合は修正案を提示。未確定のパーサ・ライセンス・フレームワークを既決と扱わない。

## 組合せ探索・仕様漏れレビュー
35/36に従う。AIの生成件数や自己評価で探索を終了しない。範囲・cursor・未処理を保持。M2は手動小規模列挙とレビュー、M3は型付き探索、M4はAI候補。仕様修正案はdraftのみ。既存schema/APIの変更は契約レビューを経る。

## 半導体固有契約
37〜40を後続拡張として参照。CSR副作用、数値幅/丸め、IP両端の規約、clock/reset domainを明示。未知の仕様をRTLから補完しない。MVPの優先順位は変更しない。

## 仕様原文保持・実装統制
GitHub等への仕様・Issue・実装指示の転記では要約・省略・無断言い換えを禁止する。条件、例外、数値、禁止事項、期待結果、表、コード例、受入条件を保持する。長文は全文を正本に登録し固定revision・節を参照する。分割時は条項対応と未割当を検査し、書込後に取得して照合する。AI解釈と原文を分離し、既存仕様を要約で上書きしない。詳細は [仕様統合・原文保持・実装統制](docs/specification-governance-20261219.md) を参照。候補仕様の正式化、既存契約の置換、未実行試験の合格扱いは行わない。
