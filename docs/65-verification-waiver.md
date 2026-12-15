# 65 検証除外・Waiver v0.13

## 1. 適用範囲
P1。既存09,24,36の詳細化。MVPは既存11の手動登録・閲覧・リンクを維持し、自動解析・外部実行は後続。既存19のschema v1を無断変更しない。

## 2. データ契約
拡張型候補: Waiver, Scope, Approval, Expiration。stable ID、snapshot/profile、instance、原文anchor、artifact digest、取得元、承認状態を保持。定義・候補・実行証跡を別管理。取得不能とゼロを区別。

## 3. 機能要求
対象義務/metric/instance/profile、理由、根拠、リスク、承認者、期限、revisionを保持。NA、到達不能、既知不具合の受容、tool制限を別分類。変更時の再承認条件を明示。

## 4. 処理・整合性
入力を版固定し、型・参照・適用構成・証跡の整合性を検査する。未対応のtool属性は原データを保持しunknownとする。09のRequirement→Acceptance→Obligation→Pattern→Checkpoint→Evidenceを維持。リンク存在だけで検証済みにしない。変更影響は10に従いstale化し、過去結果を保持する。

## 5. ブラウザWorkbench
除外前後の分母、原文、証拠、承認履歴を比較。期限切れとstaleを強調。 選択ID、snapshot、profileを共通Viewerで同期。戻る操作で選択とscrollを復元。発光なし、色と文字の併用、欠落根拠を明示。

## 6. API・CLI・MCP
20のsnapshot付き読み取りと診断契約を再利用。拡張endpoint/schemaは実装前レビューで確定。外部tool実行は自動承認しない。AI推定は候補として保持。

## 7. 評価・受入
期限切れwaiverを現行除外に使わない。既知FAIL受容をPASSへ変換しない。
- V65-AT-01: 上記fixtureの期待結果を独立oracleで確認。
- V65-AT-02: 欠落・不一致・不明状態を区別。
- V65-AT-03: 原文、コード、検証証跡へ双方向移動。
- V65-AT-04: 異snapshot/profileの証跡を混用しない。
- V65-AT-05: 未実行・DEMOを実績に含めない。

## 8. 未決事項
正式schema/API、adapter実装、fixture実ファイル、性能測定、実ブラウザ試験は未実施。本書は初稿。

## 9. 詳細実装契約 v0.23（レビュー案）
### 9.1 契約
19のWaiver正本を優先。拡張案 WaiverScope {ruleId,entityRef,profileId,instanceRef?,metricKind?,subjectDigest}、RiskRecord {category,rationale,evidenceRefs,impact,mitigation,owner,approvalRef,expiresAt,recheckConditions}。category=not_applicable/unreachable/known_defect/tool_limitation。NAは09/24の適用承認、既知FAIL受容はリスク承認であり別意味。
### 9.2 有効性
対象ID、rule、profile、意味digest、必要なinstance、承認履歴、期限をすべて照合。期限は基準時刻をUTCで固定し、expiresAt到達で無効。対象変更・根拠消失・仮定変更は再承認。期限なし許可は既存schemaと方針の明示確認まで追加しない。到達不能は91/60の範囲・仮定を確認。承認済みNAだけ該当適用分母から除外。既知FAILは元FAILを保持しrisk acceptedを別列。tool limitationをNAに自動変換しない。
### 9.3 GUI
除外前後の件数、根拠、影響、承認者、期限、再確認条件を表示。期限切れ・staleでは元不足を復活表示。提案→レビュー→承認/却下の操作を既存Reviewに委譲。
共通のID・snapshot/profile・原文根拠は19/89に従う。正式拡張型と外部adapterは別契約レビュー。MVPの手動登録・閲覧・リンク範囲を維持。
### 9.5 詳細受入（未実行）
- WVR-D01: 期限ちょうど到達で無効。
- WVR-D02: 別profileのwaiver拒否。
- WVR-D03: 意味digest変更で再承認。
- WVR-D04: 既知FAILをPASSにしない。
- WVR-D05: tool制限を自動NAにしない。
- WVR-D06: 承認なし除外は分母に残る。
