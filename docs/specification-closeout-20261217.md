# 2026-12-17 自動仕様整備の引き渡し

基準: [main 0a74815](https://github.com/yn217/AEL--Semiconductor/commit/0a74815006102cf7110409074b9d0737a29367cb)（Git tree `11004a5116552b78d4d8fb3edac7edb276ed1d9e`）。判定: **既存契約を使ったW1調査・試作は可。正式仕様凍結・製品受入は不可。** 本書は進捗の読み替えではなく、次に何を実行し何を判断するかの引き渡し。規範、レビュー台帳の状態、既存RTLは変更しない。

## 確認した成果と残り

| 対象 | 今回までの証拠 | 次に提出するもの・通過条件 |
|---|---|---|
| G0 基準・受入対応 | [静的横断監査](cross-contract-static-audit.md)は205本文を対象。[要求・受入台帳](readiness-trace-matrix.md)は96件の対応候補 | 適用する全規範節に受入または理由付き対象外を割り当て、各runnerのコマンド・依存・入力SHA・生ログ・未実行理由を記録。独立レビューで特にP0の未対応を確認する |
| G1 / DEV-001 / REM-001・002 技術選定 | [実装計画](11-mvp-implementation-plan.md)の既存候補のまま。製品の起動manifest・CI・製品ソースは基準treeの対象パスで未確認 | §2のWindows/Linux再現結果と採否記録。試した版を固定し、片方だけの合格を両OSへ一般化しない |
| G2 / DEV-003 / REM-015・021 FIFO | [規範例](22-fixture-test-oracles.md)と[24行の参照期待値](../tests/contracts/fifo-decision-oracle.json)あり。ここではDUTの実行証跡を確認していない | 正本から独立に期待値を査読し、pre occupancy 0/4/8 × reset 2通り × wr/rd 4通りを実RTL/SVAで確認。正常と故障対照の操作ログを分け、`rd_valid`は正しく`rd_data`の順序が崩れたケースをCP-01が検出することを確認 |
| G3 / DEV-002 / REM-003〜007 作業導線 | [操作試作](mockups/task-flow.html)をChromium 133・1280pxで操作。RTL候補50行への関連線、チェッカー未紐付け表示、「戻る」で候補の選択復元を確認。固定データの単体HTMLのみ | [UX-FLOW-01〜05](workbench-task-flow-proposal.md)を製品UIと実fixtureで実施。初回導線、関連線、深いリンクからの再開、キーボード操作と焦点、初見利用者での受入を記録 |
| G4 M1 / REM-008〜014 | 既存Schema・OpenAPI・索引DDLと例あり。仕様/参照計算と実サービスは別 | 実loader・parser・CLI・HTTP・索引の正負テスト。承認済みリンクと未承認候補を混在させ、追跡先・ハイライトが正しいか照合 |
| G5 M2正式契約 / CR99-01〜06 | 型・所有権、14追加API、[受付DDL](m2-request-registry-ddl-candidate.md)、[作業DBの同一tx記録](m2-work-effect-receipt-candidate.md)は候補。受付11件・既存型付き保存17件はメモリSQLite、作業DB3件はLinux一時ファイルSQLiteで確認 | §3の契約採否と故障試験、既存13 path・旧loader・旧IDの互換試験、独立レビューと明示承認。製品APIで実行していない候補試験を合算してG5合格にしない |
| G6〜G7 M2製品・リリース | 未実施 | 正式契約を採用後、有限手動の決定表・動作組合せ・仕様漏れレビューを製品で実行。実測、再現導入、残存P0ゼロ、独立レビューを揃える |

新しい通過判定はなし。G0/G2は部分達成、G1/G3/G4は未達、G5〜G7はブロック。[横断指摘18件（P0 12、P1 6）](specification-cross-review-round2.md)と[REM 55件（MVP 31、後続24）](../tests/contracts/remaining-work.json)の状態はこの引き渡しで変更しない。CR99の6件は別監査の契約差分であり、18件に足したり、件数を達成率に換算したりしない。

## DEV-001で先に比較するもの（採用前）

1. **起動・配布**: Pythonの最小loopback API＋同一originの静的UIを第一試行。まず既存のhealth契約と入出力を合わせる。配布が詰まった場合のみNode系の同じ入力・同じ合格条件の比較を追加。別originや外部公開を解決策にしない。Windows 10とLinux双方、空きポート/競合、停止後の再起動を確認。
2. **位置情報**: slang候補の結果を固定SV例の手書きspanと比較。定義元とマクロ展開元を混同しない。日本語・サロゲートペア・CRLFのMarkdown/SVでUTF-8バイトとMonacoのUTF-16位置の前後往復を照合。解釈できない構文や多義な位置は明示し、推測した範囲を確定扱いしない。
3. **機械契約**: 既存OpenAPIのヘルス/読取の契約検査から開始し、SQLiteの版・FK有効化と索引再構築を記録。候補M2の書込は足さない。OS build、実行コマンド、ツール実版・依存固定・ライセンス、fixture SHA、期待/実際、stdout/stderr・終了コードを保存し、両OSで再現してからADRに採否と不採用理由を書く。

DEV-002の実fixture読取とDEV-003の独立gold作成は、契約・ファイルの責任範囲を分離して並行可。新しい性能値や依存バージョンは今回の測定結果ではない。

## 契約の正式化前に判断すること

| 指摘 | 採否を決める対象 | 最低限の対照 |
|---|---|---|
| CR99-01・02 | 適用判定、checkpoint集約、現行証拠適格性を分離し旧EvidenceRunとの境界を確定 | 未判定・旧run・別instance・null根拠・壊れたhashを現行PASSに入れない。API/CLI/UI一致 |
| CR99-03・04 | CaseAssessment候補と派生評価の境界、およびprofileを含む新IDと旧IDの読み方 | GETで正本を作らない。軸並び、profile差、旧ID衝突、曖昧な移行をテスト |
| CR99-05・06 | HTTP応答・作業DBの確定・索引公開を別状態とする案。既存API互換、正式DDL/移行 | 2 workerで確定前・確定後応答前・索引公開前を停止。再送して副作用は一度、旧索引は旧と表示。認可失効、Windows/Linux実ファイル、移行/rollbackを別に検証 |

次の工程は **DEV-001の両OS証跡 → DEV-002/003の実fixture受入 → G4 Core → G5の独立レビュー・正式採否**。G0の台帳整備は並行できる。ここまでの自動作業は候補仕様と限定試験の整備であり、実装承認や凍結の代わりにはならない。
