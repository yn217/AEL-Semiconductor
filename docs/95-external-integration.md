# 95 外部ツール連携契約 v0.16

## 1. 範囲
P1。17/20/25/87を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: ExternalArtifactRef, CapabilityManifest, SelectionMessage。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
Diagram Harness/Editor、Timing Chart Editor、EDA、MCPとの連携候補。実際のAPI互換は未確認。artifact ID、版、instance、signal slice、時刻単位、座標系を明示。

## 4. 処理・異常系
capability交渉→読取→選択同期→応答照合。元回路図の階層・配置を維持。選択tokenで循環防止。書込はdraftと承認。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-95-01: 古い版、未対応選択、外部停止、時刻単位差で誤同期なし。
- SYS-95-02: 異snapshot/profileの混用を拒否。
- SYS-95-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-95-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。
