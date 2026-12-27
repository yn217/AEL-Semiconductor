# 半導体固有仕様 横断実装契約 v0.22
37〜54の型・解析・検証義務・GUIを共通化する後続拡張案。既存MVP範囲と19のschema v1を維持。仮fixtureの規約は製品一般の規範ではない。
## 1. 共通評価
DomainCheckRequest {snapshotId,profileId,instanceRef,contractRefs,checkKinds,scopeDigest,limits}。
DomainFinding {id,ruleId,classification,affectedRefs,sourceAnchorRefs,expected?,observed?,caseRefs,diagnosticRefs,reviewState}。
classification=invalid_input/missing_candidate/conflict_candidate/mismatch_candidate/unknown/not_applicable_candidate。確定は36のGapRecordで人が判断。検出候補を機能FAILや仕様欠落確定にしない。
## 2. 依存順
44構成→89/92階層・型→39接続・50アドレス→40 clock/reset→37 CSR・41 FSM・42 memory・43 arbitration→45 IRQ・46 RAS・47 power・49 DFT→51 transaction→52 coherency・53 chiplet→48性能→54 SoC統合。38数値演算は型確定後に独立評価可能。依存不足の判定のみblockedとし独立検査を継続。
## 3. 横断組合せ
局所Operation/phase/resourceを共通IDで参照。IP跨ぎの同時更新、reset/power介入、資源解放と再割当、error通知・clear、stall中の新要求を34のcaseへ登録。同一/異domain、資源、transactionを明示。禁止刺激の拒否義務を残す。各期待に観測点・時点・根拠を持たせる。
## 4. API候補
GET /api/v1/domain-contracts（kind,instanceRef,snapshotId,profileId,cursor）
GET /api/v1/domain-findings（ruleId,classification,scopeDigest,snapshotId,profileId,cursor）
GET /api/v1/domain-findings/{id}（根拠、caseRefs、依存、診断）
POST /api/v1/domain-checks（版固定入力、明示実行、Job参照）
20の共通envelopeとエラー規約。正式OpenAPI/Schemaは別レビュー。外部EDA実行は93/97に従う。
## 5. 評価
hardware-domain-detail-part1/part2.jsonの計90項目を実fixture/独立oracle/runnerへ展開する。正常対照、故障注入、境界、未定義、版差を必須とする。今回の記述は試験設計であり実行結果ではない。
