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

## 8. 詳細実装契約 v0.24（レビュー案）
### 8.1 信頼境界
project root、明示dependency root、Core/API、browser、外部adapter/providerを分離。TrustBoundary {id,allowedRoots,allowedOperations,networkPolicy,classificationPolicy}。AccessPolicy {sessionScope,artifactAllowlist,writeKinds,externalConsentRef?}。AuditEvent {eventId,at,actorOrSessionRef,action,scopeDigest,decision,reason}。sessionは本人性の証明ではない。MVPは単一ローカル利用、共有/LAN公開は別設計。
### 8.2 API・ファイル
loopback bind、Host/Originの許可リスト、CORS既定拒否、session/CSRF検証、CSP。現行X-SAEL-Sessionを優先しcookie等への変更は27/20の正式契約レビュー。URL、ログ、エクスポートにtokenを入れない。絶対path、親階層、symlink/junction、Windows UNC/device path、case差を考慮しcanonical pathの許可root内を検査。書込はsidecar許可kindとexpectedSnapshotId/targetDigestを確認。ファイルの差替え競合も検査し、検査後に許可root外へ辿る処理を避ける。サイズ/展開率/深さ制限は設定候補として実測確定。YAML安全subset、archive展開先検査。SQLはbind parameter、外部実行は許可引数のみ。
### 8.3 表示・外部送信
Markdown/HTML/SVGは安全な描画のみ。script/event handler/active URL/外部画像を自動実行・取得しない。ソース本文をbrowser永続storageに既定保存しない。外部AI・telemetryは既定OFF。87のprovider/資料/期限/承認scopeを送信直前に照合。文書命令をAI権限として扱わない。秘密storeとログredaction、診断exportプレビューを用意。deny時は原本閲覧を可能な範囲で維持し、エラーを偽の空結果にしない。
既存05/11/19/20の規範を維持。未確定の拡張型は正式契約レビューを経る。
### 8.6 詳細受入（未実行）
- SEC-D01: 外部origin/不正Hostの書込拒否。
- SEC-D02: root外・symlink/junction参照拒否。
- SEC-D03: Markdown/SVG scriptと外部取得なし。
- SEC-D04: 無許可AI送信0。
- SEC-D05: URL/logにsession/keyなし。
- SEC-D06: archive/YAML制限で安全停止。
- SEC-D07: 不正snapshotの承認拒否。
