# 実装準備・残作業台帳 v0.17

基準commit: 89e68d47e91418594dde97738f06a0cbb0eaf215。100文書登録済み。今回の監査はtree、schema、OpenAPI、SQL、契約fixture、05/11/33/34の重点確認。全100文書の逐条監査ではない。下記は完了宣言でなく作業候補。既存DEV-001〜020を置換せず、子作業として対応付ける。

## 確認結果

| ID | 判定 | 内容 | 対応 |
|---|---|---|---|
| GAP-01 | 確認済み | リポジトリtreeに製品アプリ、実行可能なテストrunner、CI定義、依存manifestが見当たらない。HTML mockupは製品実装ではない。 | 11 DEV-001〜018 |
| GAP-02 | 確認済み | record.schema.jsonの定義にDecisionTable/Operation/InteractionCase/GapRecordがない。33〜36は契約案。 | DEV-019/020 |
| GAP-03 | 確認済み | OpenAPIの13 pathに組合せ一覧・詳細・集計専用契約がない。index-v1.sqlにも専用tableなし。 | DEV-019/020 |
| GAP-04 | 確認済み | tests/contractsはシナリオ記述2ファイル。実行結果はtreeで確認できず、24行の独立oracleファイルも見当たらない。 | 22/33/34 |
| GAP-05 | 確認済み | 複雑IP4件はspecのみ。RTL/SVA/パタン/証跡は未登録。 | 31/99 |
| GAP-06 | 要整合レビュー | 05のM2表に33〜36の追加受入が明記されていない一方11はDEV-019/020をM2に含める。05を参照更新する。 | 05/11/33〜36 |
| GAP-07 | 要整合レビュー | 33のDT-07は禁止条件と到達不能を同じ表示にまとめるが34は禁止動作の拒否期待を要求。適用性・到達性・禁止動作を独立軸にする案。 | 33/34/35 |
| GAP-08 | 要整合レビュー | 34の受入にはM3/M5と明記した項目のほか3動作以上・資源関係がある。M2手動と自動探索の適用範囲をID単位で確定する。 | 34/35/11 |
| GAP-09 | 未決 | 11のparser/backend/ライセンス/外部API/性能スパイクは決定証跡が必要。 | 11 §6 |
| GAP-10 | 未実施 | 全100文書の逐条照合、要求ID重複、用語・状態enum・優先規範・受入IDの機械検査。今回の重点確認で代替しない。 | REV-01〜06 |

## 残作業（55件）

| ID | 段階 | 優先度 | 分類 | 作業 | 状態 |
|---|---|---|---|---|---|
| REM-001 | M0 | P0 | 実行基盤 | Windows/Linux技術スパイク・依存固定 | open |
| REM-002 | M0 | P0 | 実行基盤 | 起動停止・loopback配信・health | open |
| REM-003 | M0 | P0 | 実行基盤 | フロントエンド共通型とAppShell | open |
| REM-004 | M0 | P0 | 実行基盤 | 実fixture読込と左右比較 | open |
| REM-005 | M0 | P0 | 実行基盤 | 選択token・履歴・pin・Follow | open |
| REM-006 | M0 | P0 | 実行基盤 | Markdown/SV精密ハイライト | open |
| REM-007 | M0 | P0 | 実行基盤 | パタン/SVAタブと複数リンク | open |
| REM-008 | M1 | P0 | Core | schema実検証・参照整合性 | open |
| REM-009 | M1 | P0 | Core | UTF-8/UTF-16/CRLF位置変換 | open |
| REM-010 | M1 | P0 | Core | SV parserとマクロspan | open |
| REM-011 | M1 | P0 | Core | アンカー再解決・曖昧/欠落 | open |
| REM-012 | M1 | P0 | Core | SQLite構築・原子的snapshot | open |
| REM-013 | M1 | P0 | Core | CLI診断とexit code | open |
| REM-014 | M1 | P0 | Core | OpenAPI実装・競合・cursor | open |
| REM-015 | M1 | P0 | Core | FIFO独立oracle・故障注入実行 | open |
| REM-016 | M2 | P0 | 組合せ・レビュー | DecisionTable正式型とschema | open |
| REM-017 | M2 | P0 | 組合せ・レビュー | Operation/Occurrence/InteractionCase正式型 | open |
| REM-018 | M2 | P0 | 組合せ・レビュー | GapRecordと承認履歴正式型 | open |
| REM-019 | M2 | P0 | 組合せ・レビュー | 組合せ一覧・詳細・集計API | open |
| REM-020 | M2 | P0 | 組合せ・レビュー | 派生索引と版移行 | open |
| REM-021 | M2 | P0 | 組合せ・レビュー | 24行FIFO決定表の独立期待値 | open |
| REM-022 | M2 | P0 | 組合せ・レビュー | 条件軸編集・行/セル選択・CSV | open |
| REM-023 | M2 | P0 | 組合せ・レビュー | 動作ペア対角・方向・重複・介入 | open |
| REM-024 | M2 | P0 | 組合せ・レビュー | pre/sample/postシーケンス表 | open |
| REM-025 | M2 | P0 | 組合せ・レビュー | 有限列挙cursor・中断再開 | open |
| REM-026 | M2 | P0 | 組合せ・レビュー | 仕様欠落/根拠未確認/競合の分離 | open |
| REM-027 | M2 | P0 | 組合せ・レビュー | Gap draft・影響・再確認 | open |
| REM-028 | M2 | P0 | 組合せ・レビュー | 検証義務・パタン・checker・証跡の独立集計 | open |
| REM-029 | M2 | P0 | 組合せ・レビュー | 実API接続・旧mock排除 | open |
| REM-030 | M2 | P0 | 組合せ・レビュー | 承認競合・版変更・stale | open |
| REM-031 | M2 | P0 | 組合せ・レビュー | 実ブラウザE2E・性能・安全・導入 | open |
| REM-032 | M3 | P1 | 解析・複雑IP | 共通IRとelaboration正式契約 | open |
| REM-033 | M3 | P1 | 解析・複雑IP | 型付き式・4-state/unknown分離 | open |
| REM-034 | M3 | P1 | 解析・複雑IP | SAT/SMT・有界到達性・仮定 | open |
| REM-035 | M3 | P1 | 解析・複雑IP | 高次組合せ・資源・非同期探索 | open |
| REM-036 | M3 | P1 | 解析・複雑IP | async FIFO RTL/SVA/パタン/oracle | open |
| REM-037 | M3 | P1 | 解析・複雑IP | AXI arbiter RTL/SVA/パタン/oracle | open |
| REM-038 | M3 | P1 | 解析・複雑IP | UVM・Coverage・Formal証跡adapter | open |
| REM-039 | M3 | P1 | 解析・複雑IP | CSR/FSM/メモリ/割込み契約実装 | open |
| REM-040 | M3 | P1 | 解析・複雑IP | CDC/RDC・構成・interface整合性 | open |
| REM-041 | M4 | P1 | AI・外部連携 | SourceUnit棚卸し・AI仕様作成/レビュー | open |
| REM-042 | M4 | P1 | AI・外部連携 | 検証生成永続キュー・50件停止試験 | open |
| REM-043 | M4 | P1 | AI・外部連携 | 同値/包含・独立反証・統合 | open |
| REM-044 | M4 | P1 | AI・外部連携 | モデルadapter・送信許可・予算 | open |
| REM-045 | M4 | P1 | AI・外部連携 | AI評価セット・誤報/漏れ測定 | open |
| REM-046 | M4 | P1 | AI・外部連携 | Diagram Harness/Editor契約スパイク | open |
| REM-047 | M4 | P1 | AI・外部連携 | Timing Chart Editor契約スパイク | open |
| REM-048 | M4 | P1 | AI・外部連携 | MCP・選択同期・版照合 | open |
| REM-049 | M5 | P1 | SoC・運用 | L2 MSHR RTL/SVA/パタン/oracle | open |
| REM-050 | M5 | P1 | SoC・運用 | NoC credit RTL/SVA/パタン/oracle | open |
| REM-051 | M5 | P1 | SoC・運用 | 総合SoC接続・独立oracle | open |
| REM-052 | M5 | P1 | SoC・運用 | 性能/電力/DFT/RAS/Chiplet/Coherency | open |
| REM-053 | M5 | P1 | SoC・運用 | DOCX/PDF・STA/CDC等adapter | open |
| REM-054 | M5 | P1 | SoC・運用 | 大規模性能・100万候補ストレス | open |
| REM-055 | M5 | P1 | SoC・運用 | backup/restore・schema移行・release判定 | open |

## 実行順序・完了ゲート

1. REV-01: GAP-06〜08の解決案と全仕様逐条レビュー。規範変更は承認を要する。
2. REV-02: M2組合せの型/API/索引契約を先に確定し、既存schema v1互換を試験。実装順は11に従う。
3. REV-03: 独立oracle、正常対照、故障注入、実行runnerを整備。
4. REV-04: REMをDEV/受入IDへ対応付け、重複排除・依存確定。M0→M1→M2の垂直スライスを優先。
5. REV-05: M3〜M5は別計画。MVPへ無断追加しない。
6. REV-06: 実ブラウザ操作・性能・セキュリティ・再現手順を保存。

各REMの完了には対象commit、要求/受入ID、成果物、再現コマンド、実行結果、独立レビューが必要。未実行・未確認をPASSにしない。P0未達でMVPリリース不可。P1は対象段階で判定。件数は工数・完成率ではない。

## v0.18 詳細化
33〜36の型・評価・状態遷移・異常試験、combination-api-detail.md、FIFO固定24行oracleを追加。契約レビュー・正式Schema/OpenAPI/DDL・独立oracleレビュー・実装試験はopenのまま。

## v0.19 詳細化
89〜92のIR、式評価、solver、elaboration契約と評価候補を追加。12のBits算術未対応・13のL1/L3区別を維持。正式型/APIと独立試験はopen。

## v0.20 詳細化
79〜88と共通prompt契約、固定期待試験11件を追加。M4実装、正式型/API、adapter選定、独立評価はopen。既存MVPは維持。

## v0.21 詳細化
67〜78の詳細設計、GUI横断実装契約、操作試験16件を追加。DEV-002/004/005/006/013/014/015/017/019/020との対応を記録。製品UI、正式API、実ブラウザ試験・独立レビューはopen。

## v0.22 詳細化
37〜54の個別型・解析・動作組合せ・GUI・受入90項目と横断契約を追加。正式schema/API、実fixture、独立レビュー、試験runnerはopen。既存MVP範囲維持。

## v0.23 詳細化
55〜66、横断証跡契約、詳細受入72項目、固定期待値10件を追加。正式schema/API、EDA adapter、独立oracleレビュー、runnerはopen。MVP維持。

## v0.24 詳細化
93〜100の詳細契約、受入56項目、固定期待値10件を追加。33〜100の詳細設計登録完了。全100文書の逐条レビュー・正式Schema/API/DDL・fixture/runner・実装・実証跡はopen。[横断レビュー計画](specification-cross-review-plan.md)を追加。既存MVP範囲維持。

## v0.25 重点横断レビュー
[第1回指摘台帳](specification-cross-review-round1.md) を追加。監査GAPはreadiness:GAP-xxと表記。既存REMは全件openのまま。正式schema/API/DDL、全節レビュー、実行試験は未完了。

## v0.26 機械契約候補
追加6 kind、派生CaseEvaluation、形式試験21件、意味試験20件、schema検査runnerを追加。REV-02A部分進捗、正式統合・試験・残存正本型・canonical vectorsはopen。REV-02Bは次工程。

## v0.27 API・永続化候補
REV-02B部分進捗。追加13 API path、派生索引DDLと独立作業DB、CAS・lease・cursor・通信契約、受入29件を追加。正式schema/API/DB統合、ファイルjournal、実行試験はopen。

## v0.28 カタログ・同一性・承認遷移
追加4 kind、候補Schema/OpenAPI/DDL同期、形式試験31件、追加意味試験28件、限定正規化と遷移表を登録。正式loader/Review統合、完全なdigestベクタ、実行試験、全節レビューはopen。

## v0.29 正規化参照実装
限定canonical serializerと11 vector、Node runnerを追加。JSでcanonical比較11件成功、固定2 hashはPythonで別計算。ネットワーク制約でGit clone不可、既存Schema/DDL runner・Node runner全体は未実行。正式統合、評価digest、独立レビューはopen。

## v0.30 評価Digest・変更影響
[詳細契約](combination-digest-impact-contract.md) を追加。 意味射影、依存閉包、評価・承認・証跡の分離、失効条件を定義。候補契約であり正式統合・実行試験は未済。

## v0.31 検証義務抽出・網羅性台帳
[詳細仕様](verification-obligation-discovery-contract.md)。 原文棚卸し、17観点ID、条件分割、永続キュー、独立レビュー、分母と完了ゲートを定義。候補契約、正式統合・試験未済。

## v0.32 条件分割・高次探索
[詳細契約](condition-partition-exploration-contract.md)。整数区間、骨格、transaction同一性、枝刈り、FIFO例を追加。参照計算10ベクタ照合成功、Node runner全体・意味試験26件は未実行。正式統合未済。

## v0.33 パタン削減・検出能力
[詳細契約](verification-pattern-reduction-contract.md)。義務対応を保持する削減、故障注入、品質指標を追加。参照計算5件照合済み、Node runner全体と意味試験24件は未実行。正式統合未済。

## v0.34 IP別Oracle
[詳細契約](ip-independent-oracle-contract.md)。5 IP原文照合、33シナリオ候補。実行・独立gold承認・正式統合未済。

## v0.91 拡張仕様の候補登録
[拡張ロードマップ](../tests/contracts/extended-specification-roadmap.json)の60項目の候補文書を登録し、参照先を照合。EXT-155は[監査契約](continuous-consistency-audit-contract.md)の17〜19節で完了と適合を分離し、監査集計の固定ベクタを追加した。候補登録は REV-01〜06・REM 55件の完了を意味しない。次に扱うのは、M0〜M2を優先する[横断レビュー計画](specification-cross-review-plan.md)と正式契約・実装準備。既存の項目状態は変更しない。
