# 70 多画面比較・同期表示 v0.14

## 1. 範囲
P0。07/21/23を補完。MVP範囲は11を優先。

## 2. 機能・操作要求
M2は2ペイン、M3は3ペイン、4は後続候補。3ペイン40:35:25、各360px以上。pin/Follow OFF尊重、tokenで遅延応答破棄、programmatic reveal再発火禁止。

## 3. 状態契約
project/snapshot/profile/instance、stable ID、選択tokenを保持。表示状態と正本を分離。共通Viewerを再利用し、発光や常設右Inspectorを禁止。loading/ready/partial/error/staleを区別。失敗時は既存表示を保持し再試行可能。書込みは明示承認と版照合。

## 4. 受入
- GUI-70-01: 高速連続選択、左右交換、最大化で位置保持。
- GUI-70-02: 版変更・遅延応答で誤表示なし。
- GUI-70-03: 原文と関連成果物へ双方向移動、履歴復元。
- GUI-70-04: 1280×720、1920×1080、2560×1440、ライト/ダーク、125%/150%で操作確認。
- GUI-70-05: 実fixture/API、DOM、選択ID、操作録画で評価。画像のみは不可。

## 5. 未決事項
正式型/API、詳細コンポーネント、性能測定、実ブラウザ試験は未実施。初稿。

## 6. ペイン同期・イベント詳細（v0.21）
### 6.1 状態モデル
Workspace {context,panes[],activePaneId,layoutMode,history[],historyIndex,selection,contextEpoch}。Pane/Tabは07を継承。layoutMode=two/three/maximized（threeはM3）。followMode=on/off。pinはタブ置換禁止であり選択位置固定とは別。TabKey=artifactId+viewKind+snapshotId+profileId（instance表示がある場合はinstanceRef追加）。旧版タブは保持するが現行の自動追従対象にしない。
### 6.2 選択イベント
UserSelection→token発行→context検査→trace検索→候補整列→対象pane決定→reveal。応答採用条件はtoken、contextEpoch、snapshot/profile、対象タブの一致。各対象paneにreveal requestを発行し、結果が後着でも新しい選択を上書きしない。programmatic revealはユーザーイベントを再発火しない。手動scrollは選択変更ではない。候補のみ/間接のみ/曖昧/欠落の場合は関連一覧を更新し勝手に飛ばない。
### 6.3 操作結果
|操作|状態更新|
|---|---|
|pin|対象タブの置換を禁止、関連一覧は更新|
|Follow OFF|対象paneの位置とactive tabを維持|
|Swap|左右のタブ集合・viewStateを交換、比率維持|
|Maximize|元layout保存、選択paneのみ表示|
|Restore|元layout復元、選択/scroll維持|
|Back/Forward|履歴時のcontext・タブ・選択・位置を復元|
|Context change|epoch加算、進行中応答取消/破棄、旧版保持|
Historyは明示ナビゲーションで記録し、programmatic revealとscroll単独では追加しない。連続履歴の同一状態はまとめる。履歴snapshot欠落時は理由と現行版を開く操作を提供。
### 6.4 3ペイン
M3で仕様/RTL/パタンの40:35:25を初期比率。360px下限を満たすよう調整し、合計下限が収まらなければ2ペインへ退避。非表示paneのタブと状態は破棄しない。M2の2ペイン操作を優先し、4ペインは未決。
### 6.5 受入追加
SYNC-D01 100連続選択の逆順応答で最後のみ採用。SYNC-D02 Follow OFF位置維持。SYNC-D03 pinタブ無断置換なし。SYNC-D04 programmatic loopなし。SYNC-D05 swap/maximize/restore完全復元。SYNC-D06 旧版タブと現行の誤同期なし。SYNC-D07 3→2退避でタブ保持（M3）。
