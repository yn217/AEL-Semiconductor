# v0.93 GUI統合実装契約（候補）
21、77、workbench-ui-implementation-detail、rendering-performance-contract、v0.90〜92を照合。既存07/21/23/77の寸法・MVP・画面IDを優先。既存ファイルは変更しない。

## 1. 画面構造
AppShell > ProjectContextBar / Navigator / WorkspaceHost / StatusBar。WorkspaceHost > CompareWorkspace / MatrixWorkbench / DecisionTableWorkbench / InteractionWorkbench / GapWorkbench。CompareWorkspace > PaneHost[] > PaneHeader / LocationBar / TraceBar / ViewerHost。ReviewDrawerは比較を置換しない。既存WB-01〜08のIDを維持し、新規画面のIDは正式台帳で決定。常設右Inspector、発光、過剰KPI、カードだけの仕様表示は禁止。
既定左右45:55、navigator240px（180..360、折畳40）、App44、Context36、toolbar36、tabs34、Location28、Trace32、Status26、divider hit8。本文最小高240、pane幅360目標。1280×720はnavigator折畳優先。実CSS viewportで判定。狭い場合は明示単pane切替、位置保持。divider double clickは50:50。

## 2. レイアウト候補
MVPは単pane、左右2pane、上下2pane（既存契約との照合後採用）。3paneは拡張候補: 左仕様、中央RTL、右検証、または左仕様・右上下RTL/検証。4paneは後続候補。pane最小寸法不足時は勝手にタブを閉じず切替を提示。各paneは独立scroll、pin、Follow、履歴、最大化。共通context固定、旧snapshot比較は明示read-only。3paneをMVP必須にしない。

## 3. 共通コンポーネント
|部品|入力|イベント|
|---|---|---|
|ContextBar|project/snapshot/profile/index state|changeContext|
|PaneHost|paneId/tabs/activeTab/layout|open/close/pin/swap|
|ViewerHost|artifact/context/capabilities|select/reveal|
|TraceBar|Core links/counts/resolution|next/prev/open|
|VirtualGrid|column model/page/cursor/selection|sort/filter/select|
|StateBadge|Core projection/reason|inspect|
|EvidenceDrawer|run/checkpoint/freshness|revealEvidence|
|ReviewDrawer|draft/expectedRevision/digest|preview/submit|
|DiagnosticPanel|diagnostics/scope|reveal/filter|
|JobProgress|run/frontier/counts|pause/resume/cancel|
|EmptyState|reason/retryability|retry|
表示型とwire型を分離。判定をReact component内に複製しない。色と文字/記号を併用。

## 4. Viewer契約
open、reveal、setHighlights、getViewState/restoreViewState、onUserSelection、getCapabilitiesを21から継承。SpecDocumentViewは原文blockとsource map、SourceCodeViewはMonaco候補とbyte/Unicode座標変換、PatternViewはstimulus/expected/checkpoint、EvidenceViewは原本ログ参照。Diagram/Timingは後続adapter、元図layoutDigest維持。programmatic revealはuser eventを再発行しない。非対応精密範囲を捏造しない。

## 5. 状態とイベント
ContextStore、WorkspaceStore、SelectionStore、DataCache、ReviewDraftStoreを維持。RendererStateはpane-local、永続正本と分離。Selection={context,originPane,token,entityId?,fieldId?,anchorId?,span?,instancePath?}。command→reducer→effect→response→selector→render。contextEpochとselectionTokenの両方を照合。旧応答はcacheへ保存可能でも現行選択には反映しない。pin paneは自動切替しない。複数候補はchooser、missingは理由、unsupportedは原文閲覧のみ。戻る/進むはcontext・pane・tab・scroll・filter・cellを復元。
選択例: DecisionTable cell→Core trace→仕様条件/RTL/期待値→対応paneを最小scroll→戻るで元cell復元。Trace未解決なら適当な行へjumpしない。

## 6. 真理値表・動作組合せ
DecisionTable: 固定header、条件列と出力列の区別、行列仮想化、条件値/期待/仕様定義/到達性/検査結果/鮮度を別表示。0/1/X/Zとdon't-care/未定義を混同しない。巨大ordinalは文字列。未生成領域を空欄PASSにしない。セル編集はdraft→差分→検査→承認→再索引。
InteractionWorkbench: operation軸、同時/前後/重複/割込の関係filter、sparse cell、選択caseのoccurrence/phase/resource/expectedをdrawerで表示。行列の対称性をsame_edge以外へ無条件適用しない。時系列はdomain/edge/tickを保持。GapWorkbenchは候補/確認/却下と対応進捗を分離。AI生成候補は未承認。
Matrixは義務単位とcheckpoint単位を切替、分母未知/NA/waiver/staleを明示。v0.90のCore射影を使用しUI独自PASS率禁止。

## 7. 非同期・異常
loading/ready/partial/error/stale/unavailableを区別。loading中は旧表示を明示して保持、別contextの旧表示を現行と称さない。通信切断はcached read-only、409はdraft保持とrebase、503は索引待ち、権限拒否は機密cache破棄。書込abortを取消と同義にしない。再送はv0.91 requestId規則。復旧要求時は編集停止。部分索引の0件を欠落なしと表示しない。

## 8. 描画と性能
既存p95初期1500ms、選択150ms、非cache10k行open500msを維持。UI100msは追加候補の入力応答指標で既存選択完了150msと区別。DOM仮想化、可変高block測定、行列window、overscan、scroll anchor、Worker decode、Transferable、rAF dirty更新。Reactはshell、図面primitiveはrenderer。全階層/全波形/全組合せ初期転送禁止。WebGL2/Canvas2D比較、GPU喪失縮退、LODで接続や短pulseを消さない。cache keyにsnapshot/profile/artifact/layout/renderer/chunk/LODを含む。visible pinとLRU、pane disposeで解放。性能目標は既存rendering契約を維持し未測定。

## 9. 操作・保存
キーボード候補: F6 pane巡回、Alt+Left/Right 履歴、Ctrl+F active viewer検索、Escape drawer/chooser閉、divider矢印調整。ブラウザ/Monacoとの衝突を実機確認し既存shortcutを優先。IME入力中にshortcut発火禁止。focus復元、ARIA grid、仮想行の論理index、非色依存、125/150%対応。
WorkspaceState formatVersion/project/context/layout/panes/ratios/navigator/drawer/filters/history。ブラウザ個人設定候補、本文・秘密保存禁止。300ms debounce候補。破損は安全既定、旧snapshot消失はunavailable、異project復元禁止。保存失敗で正本変更なし。

## 10. 実装順と受入
P0 Shell/2pane/context、P1 Viewer/selection/history、P2 実API/virtual grid、P3 decision/interaction/gap、P4 review/evidence/異常、P5 性能・アクセシビリティ、後続3pane/外部renderer。DEV-002/004/005/006/013/014/015/019/020/017に対応候補。
GUI-U01〜32（未実行）: 01既定寸法、02狭幅、03上下切替、04pin、05最大化復元、06divider keyboard、07原文精密span、08Unicode、09双方向選択、10複数候補、11missing、12循環防止、13旧応答、14profile変更、15履歴復元、16真理値表巨大ordinal、17未生成、18 X/Z、19期待変更draft、20動作非対称、21異domain、22 stale PASS、23 waiver、24 partial、25通信切断、26 CAS競合、27再送、28設定破損、29 IME/ARIA、30 viewport/theme/DPR、31 100回pane開閉解放、32性能。
実fixture/API、DOM/ARIA、選択ID、span、scroll、操作列、画像、raw timingを保存。画像だけで合格不可。1280×720/1920×1080/2560×1440、light/dark、125/150%。既存7画面レビューセット維持。
## 11. 残作業
03/07/23/33/34の全節照合、画面ID・shortcut台帳、正式TS props、実装・ブラウザ試験、外部API照合、独立レビュー。3pane以上・上下切替の正式採用は未決。既存機械契約は変更なし。次回v0.94解析エンジン技術選定。
