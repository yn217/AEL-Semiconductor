# 93 EDAツールAdapter v0.16

## 1. 範囲
P1。25/57/58/60/61/63を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: AdapterCapability, ImportManifest, RawArtifact, NormalizedEvidence。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
VCS、Xcelium、STA、CDC/RDC、Formal等を候補とし、対応版と正規入出力を宣言。独自バイナリを無断解析しない。

## 4. 処理・異常系
原本digest→format検査→正規化→診断→snapshot照合→冪等登録。未知属性は原本参照を残す。実行は別runnerと明示承認。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-93-01: 異版レポート、途中切断、単位差、重複import、tool errorを検出。
- SYS-93-02: 異snapshot/profileの混用を拒否。
- SYS-93-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-93-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。

## 8. 詳細実装契約 v0.24（レビュー案）
### 8.1 Adapter境界・能力宣言
AdapterCapability {adapterId,adapterVersion,toolName,supportedToolVersions,formatVersions,artifactKinds,metrics,readOnly,limitations}。toolNameだけで対応判定しない。初期実装は09/19のEvidenceRun manifest取り込み。VCS/Xcelium、STA、CDC/RDC、Formal、UCIS等は個別スパイクで実フォーマットとライセンスを確認。FSDBは61の正規SDK/変換の制約を維持。
ImportManifest {importId,adapterId,adapterVersion,toolVersion,runId?,snapshotId,profileId,compileDigest,inputArtifacts[],requestedKinds}。RawArtifact {artifactRef,relativePath,byteLength,sha256,format,mediaType}。NormalizedEvidence {kind,recordRef,rawArtifactRef,rawLocator,unit,quality,diagnostics,scopeDigest}。原本の行・レコード位置を保持し、正規化時に意味を推測しない。
### 8.2 取り込み状態
received→validated→parsed→normalized→checked→committed。途中失敗はfailed、部分対応はpartialとし、原本参照・対象外範囲・診断を保存。dry-runは正本変更なし。パス・容量・hash・版→format→単位→instance→snapshot/profile→参照整合の順で検査。途中切断は完了報告として受理しない。runId+manifest digestの冪等性は19/63を優先。同一ID異digestは409。古い版の証跡は履歴、現行判定は不可。
### 8.3 実行とGUI
初期Adapterはread-only。外部実行は明示承認済みrunnerの別機能。任意shell、無許可環境変数、ライセンス情報のログ保存は禁止。Workbenchにtool/版、対象範囲、取得済み・未取得metric、原本・正規化値、診断を表示。STAのslack/単位/corner、CDC/RDCのcrossing/waiver、coverageのmetric universe、Formalの仮定・boundは別契約を使用。実際のtool PASSを要求全体のPASSへ変換しない。
既存05/11/19/20の規範を維持。未確定の拡張型は正式契約レビューを経る。
### 8.6 詳細受入（未実行）
- EDA-D01: 対応版外のレポートでunsupported。
- EDA-D02: 途中切断でcomplete=false。
- EDA-D03: ps/ns換算と元単位を保持。
- EDA-D04: 同runId同digest再取込冪等。
- EDA-D05: 同runId異digestで409。
- EDA-D06: 未知metricを0/PASSにしない。
- EDA-D07: 無許可外部実行を拒否。
