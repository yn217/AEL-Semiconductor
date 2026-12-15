# 66 検証完了・Sign-off v0.13

## 1. 適用範囲
P0。既存05,09,24,35,65の詳細化。MVPは既存11の手動登録・閲覧・リンクを維持し、自動解析・外部実行は後続。既存19のschema v1を無断変更しない。

## 2. データ契約
拡張型候補: SignoffPolicy, Gate, ReviewDecision, Baseline。stable ID、snapshot/profile、instance、原文anchor、artifact digest、取得元、承認状態を保持。定義・候補・実行証跡を別管理。取得不能とゼロを区別。

## 3. 機能要求
対象snapshot/profile、必須義務、checkpoint、coverage目標、formal/static結果、未解決gap、waiver、証跡鮮度を固定。各gateはpass/fail/incomplete/NAを独立判定。未承認分母、unknown、staleは完了にしない。承認済みリスクは別記。

## 4. 処理・整合性
入力を版固定し、型・参照・適用構成・証跡の整合性を検査する。未対応のtool属性は原データを保持しunknownとする。09のRequirement→Acceptance→Obligation→Pattern→Checkpoint→Evidenceを維持。リンク存在だけで検証済みにしない。変更影響は10に従いstale化し、過去結果を保持する。

## 5. ブラウザWorkbench
IP別gate表から未達義務・仕様原文・検証結果へ移動。承認者、基準版、根拠をexport。 選択ID、snapshot、profileを共通Viewerで同期。戻る操作で選択とscrollを復元。発光なし、色と文字の併用、欠落根拠を明示。

## 6. API・CLI・MCP
20のsnapshot付き読み取りと診断契約を再利用。拡張endpoint/schemaは実装前レビューで確定。外部tool実行は自動承認しない。AI推定は候補として保持。

## 7. 評価・受入
全test exit0でも未評価checkpointがあればincomplete。仕様改版で旧signoffを現行扱いしない。
- V66-AT-01: 上記fixtureの期待結果を独立oracleで確認。
- V66-AT-02: 欠落・不一致・不明状態を区別。
- V66-AT-03: 原文、コード、検証証跡へ双方向移動。
- V66-AT-04: 異snapshot/profileの証跡を混用しない。
- V66-AT-05: 未実行・DEMOを実績に含めない。

## 8. 未決事項
正式schema/API、adapter実装、fixture実ファイル、性能測定、実ブラウザ試験は未実施。本書は初稿。

## 9. 詳細実装契約 v0.23（レビュー案）
### 9.1 データ
SignoffBaseline {snapshotId,profileRefs,requirementDigest,obligationDigest,policyVersion,selectedRunRefs,aggregationPolicyRefs,waiverRefs}。GateDefinition {id,kind,required,scope,criterion,requiredEvidenceKinds}。GateResult {gateRef,status,memberRefs,blockingRefs,riskRefs,evidenceRefs,reason}。status=pass/fail/incomplete/NA。ReviewDecision {baselineDigest,gateResultDigest,actorRef,decision,reason,at}。
### 9.2 判定順
(1) 対象版と必須範囲承認、(2) 仕様gap/適用未決/義務棚卸し、(3) 計画・実装リンク、(4) 全必須checkpointの現行証跡、(5) 規定coverage/formal/static結果、(6) waiver有効性と残リスク、(7) 人レビュー。閾値はIP/製品の採用基準から取得し一律100%を作らない。未定義閾値はincomplete。必須gate failは合格不可、incomplete/unknown/staleも合格不可。NAは承認根拠必須。既知FAIL受容は別の例外リリース判断候補でありgate PASSにしない。未達を隠すために対象集合やrunを変更しない。
### 9.3 GUIと出力
IP/profile別gate表に分子/分母、未達、根拠、責任者、リスクを表示。選択gate→義務→checkpoint→原文/コード/証跡。exportにはbaseline digest、集約条件、全gate、未解決項目、承認履歴を含める。仕様改版後は旧signoffを履歴として保持し現行判定を再計算。
共通のID・snapshot/profile・原文根拠は19/89に従う。正式拡張型と外部adapterは別契約レビュー。MVPの手動登録・閲覧・リンク範囲を維持。
### 9.5 詳細受入（未実行）
- SIGN-D01: 全test exit0でも未評価checkpointでincomplete。
- SIGN-D02: 必須gate failで合格不可。
- SIGN-D03: 未承認分母でincomplete。
- SIGN-D04: 旧版PASS/DEMO除外。
- SIGN-D05: 既知FAIL受容は別リスク。
- SIGN-D06: 版変更で旧signoffを現行扱いしない。
