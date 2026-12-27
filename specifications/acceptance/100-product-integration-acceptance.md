# 100 製品統合仕様・最終受入基準 v0.16

## 1. 範囲
P0。05/11/24/66/88/96/97/99を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: ReleaseScope, RequirementGate, AcceptanceEvidence, ReleaseDecision。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
M0〜M5の段階別適用範囲を固定。100文書の存在は完成条件ではない。MUST、対象外、未対応、未実行、FAIL、staleを独立管理。

## 4. 処理・異常系
要求→実装task→受入ID→実行証跡の追跡表を作成。横断矛盾、重複、未決型/API、fixture不足をレビュー。M2はDEV-001〜020を優先し後続機能を混入しない。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-100-01: MUST未達、証跡欠落、旧版結果、未承認waiverでrelease不可。人の承認と再現手順を保存。
- SYS-100-02: 異snapshot/profileの混用を拒否。
- SYS-100-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-100-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。

## 8. 詳細実装契約 v0.24（レビュー案）

実装中の `release_gate.py` は M2 の固定範囲を検査します。M0/M1およびM3〜M5の判定には各段階の範囲と受入の契約レビューが必要です。これらの段階では `STAGE_POLICY_NOT_IMPLEMENTED` を返します。
### 8.1 段階と範囲
ReleaseScope {stage,baselineCommit,requirementIds,acceptanceIds,devTaskIds,excludedIds,policyDigest,approvalRef}。M0操作プロトタイプ、M1実データCore、M2ブラウザMVP、M3複雑IP/解析/実証跡、M4 AI/外部連携、M5大規模SoC/追加EDA。05/11の段階定義を優先し、33〜36のM2対象をDEV-019/020に対応。P0の詳細化優先度をMVP MUSTと同一視しない。
### 8.2 要求・証跡
RequirementGate {requirementId,acceptanceId,devTaskId,stage,applicability,status,evidenceRefs,blockingReason}。AcceptanceEvidence {testId,commit,fixtureDigest,environment,command,expected,actual,result,artifactRefs,reviewRef?}。status=pass/fail/incomplete/not_run/NA/stale。NAは承認と根拠が必要。スクリーンショット、JSON期待値、実行ログの種類を分け、試験仕様を実績に数えない。
### 8.3 Release gate
(1) 仕様と受入scope固定、(2) MUST/DEV成果物、(3) 正式schema/API/DB契約試験、(4) 実ブラウザE2E、(5) 性能03/05、(6) セキュリティ・データ非破壊、(7) オフライン導入・復旧、(8) 独立レビュー。MUST未達、P0不具合、版混在、偽PASS、無許可送信、破壊的書込をblocking。未実行、根拠不足、staleは合格不可。後続機能はscopeから明示分離。承認済みリスクでも既知FAILをPASSにしない。製品リリース判定は66の半導体検証Sign-offとは別。
### 8.4 横断レビューの終了基準
REV-01全100文書の逐条確認、規範優先・矛盾・ID重複・用語・状態enum、REV-02正式型/API/DB、REV-03実fixture/独立oracle、REV-04全DEV/受入対応・依存順、REV-05後続分離、REV-06実GUI/性能証跡。各reviewに対象文書digest、指摘ID、対応差分、検証結果、承認を保存。詳細化済み件数は仕様完成やrelease率に変換しない。
### 8.5 判定
ReleaseDecision {scopeDigest,gateDigest,decision,reviewerRefs,unresolvedRefs,riskRefs,decidedAt}。decision=not_ready/ready_for_review/approved/rejected。Coreはready_for_reviewまで、人の明示操作でapproved。版変更で現行判定を再計算し履歴を保持。
既存05/11/19/20の規範を維持。未確定の拡張型は正式契約レビューを経る。
### 8.6 詳細受入（未実行）
- REL-D01: MUST未実装でnot_ready。
- REL-D02: 未実行契約をPASSにしない。
- REL-D03: 旧版/DEMOを受入証跡から除外。
- REL-D04: 後続scopeをMVPに混入しない。
- REL-D05: 未承認NAで合格不可。
- REL-D06: 性能・安全・E2E根拠不足で合格不可。
- REL-D07: 人以外のrelease承認拒否。

### 独立レビューの識別

M2のReleaseScopeに `implementationAuthorIds` を記録し、scope digestに含める。独立レビューの `reviewerId` はこの一覧に含まれてはならない。著者一覧が未指定、重複、空の場合も独立レビューは未確認とする。scope変更後は人による再承認が必要となる。
