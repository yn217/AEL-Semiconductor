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

## 8. 詳細実装契約 v0.24（レビュー案）
### 8.1 接続契約
CapabilityManifest {toolId,toolVersion,contractVersion,readCapabilities,selectionKinds,coordinateKinds,writeCapabilities,limitations}。ExternalArtifactRef {toolId,artifactId,revisionDigest,profileId,kind,sourceMapDigest?}。SelectionMessage {messageId,correlationToken,originClientId,originPaneId?,snapshotId,profileId,artifactRef,selectionKind,selectionPayload,cause}。selectionKind=instance/port/net/signal_slice/time_range/diagram_element。payloadは階層path segments、要素ID、bit範囲、domainRef、localEdgeまたはabsolute tick/unitを型別に持つ。未知kindはunsupported。
### 8.2 同期手順
capability取得→版固定artifact取得→対応ID解決→選択要求→応答照合→overlay。状態=resolved/ambiguous/missing/stale/unsupported/offline。自動追従は現行snapshot/profileとartifact digestの一致、承認済みmapping、Follow ONの場合のみ。候補複数は選択一覧。programmatic/correlationTokenの再発火禁止。外部応答後に選択が変更済みなら破棄。切断時は既存図を保持しoffline表示。外部停止を本体閲覧不可にしない。
MCP の `verify_selection` で図面要素を解決する際は、`selectionPayload` に `viewId`、`elementId` と `revision`、`contentHash`、`snapshotId`、`profileId`、`contractVersion` を要求する。版情報不足は unsupported、版不一致は stale とし、現在版を補完しない。`python -B tests/unit/test_mcp.py McpTests.test_diagram_selection_resolves_only_current_registered_element` で確認できる。実外部クライアントとの往復は未確認。

### 8.3 図・波形・MCP
Diagram Harness/Editorは既存module/instance/port/net IDに対応させ、基本回路図の階層・配置・配線を固定。強調は別overlay。未対応要素を架空配線で補わない。Timing Chart Editorはsignal ID、cycle/domainまたは絶対時刻の単位・基準を明示し、期待図と実測波形を区別。異domainのcycleを共通化しない。MCPはread-onlyを初期能力とし、draft以外の書込不可。各リポジトリの実データ形式・APIは未確認でありadapter/transport/認証方式は契約スパイク後に確定。
既存05/11/19/20の規範を維持。未確定の拡張型は正式契約レビューを経る。
### 8.6 詳細受入（未実行）
- EXT-D01: 古いartifact digestの追従拒否。
- EXT-D02: 同名別instanceを区別。
- EXT-D03: 元図の配置・配線digest不変。
- EXT-D04: correlation tokenで循環停止。
- EXT-D05: 異domain cycle誤同期なし。
- EXT-D06: 外部停止で本体閲覧継続。
- EXT-D07: 未対応mappingは架空生成しない。
