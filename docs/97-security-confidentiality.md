# 97 セキュリティ・機密情報保護 v0.16

## 1. 範囲
P0。14/27/32/87を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: TrustBoundary, AccessPolicy, AuditEvent, ExportPolicy。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
ローカル既定、loopback bind、同一origin、外部送信既定OFF。project root外参照、symlink逸脱、path traversal、XSS、CSRF、prompt injection、秘密漏洩を脅威として扱う。

## 4. 処理・異常系
入力検査、最小権限、秘密store、送信範囲承認、監査。HTML/Markdownを安全に描画。ログの秘密除去。外部公開は別設計。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-97-01: 悪意ある文書命令、外部path、script、未許可送信を拒否し通常閲覧を維持。
- SYS-97-02: 異snapshot/profileの混用を拒否。
- SYS-97-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-97-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。
