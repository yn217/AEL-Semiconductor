# 77 Workspace・画面レイアウト v0.14

## 1. 範囲
P0。07/21/23を補完。MVP範囲は11を優先。

## 2. 機能・操作要求
project別にタブ、比率、pin、Follow、scroll、filter、履歴保存。既定左右45:55、navigator240px、drawer閉。個人設定と正本を分離。

## 3. 状態契約
project/snapshot/profile/instance、stable ID、選択tokenを保持。表示状態と正本を分離。共通Viewerを再利用し、発光や常設右Inspectorを禁止。loading/ready/partial/error/staleを区別。失敗時は既存表示を保持し再試行可能。書込みは明示承認と版照合。

## 4. 受入
- GUI-77-01: 再起動復元、破損設定は安全な既定、1280×720でナビ折畳。
- GUI-77-02: 版変更・遅延応答で誤表示なし。
- GUI-77-03: 原文と関連成果物へ双方向移動、履歴復元。
- GUI-77-04: 1280×720、1920×1080、2560×1440、ライト/ダーク、125%/150%で操作確認。
- GUI-77-05: 実fixture/API、DOM、選択ID、操作録画で評価。画像のみは不可。

## 5. 未決事項
正式型/API、詳細コンポーネント、性能測定、実ブラウザ試験は未実施。初稿。

## 6. Workspaceレイアウト・保存詳細（v0.21）
### 6.1 寸法
07/23のCSS pxを規範とする。App44、Context36、比較toolbar36、Pane tabs34、Location28、Trace32、Status26。Navigator240（180..360、折畳40）、divider hit area8、2ペイン45:55。本文最小240px高、各pane360px幅を目標。1920×1080でnavigator開、1280×720では折畳を優先。ブラウザの実viewportから計算し物理解像度と混同しない。拡大で2pane下限を満たせない場合は03のMUSTに従い明示的な単pane切替をMVPで提供し、両paneの選択・タブ・位置を保持する。drawer開は120..480、本文下限でclamp。
### 6.2 保存契約
WorkspaceState {formatVersion,projectId,context,layoutMode,paneRatios,panes[],navigatorState,drawerState,filters,history,updatedAt}。viewStateはanchor/scroll/cursor/fold/search。保存先はブラウザ内のプロジェクト別個人設定候補、仕様やRTL本文、API keyは保存しない。旧snapshotが存在しない場合はタブをunavailableにし現行版への明示切替を提供。破損状態は既定を適用し診断。異project間にタブを復元しない。
### 6.3 操作
dividerドラッグ中は比率を連続更新し、終了時に保存。double clickは03に従い均等50:50へ変更する。新規workspaceの初期45:55とは区別。キーボード調整も提供。layout最大化は一時状態、復元用比率を保持。保存頻度はdebounce 300msの提案、書込失敗は通知し正本は不変。履歴とUI設定の上限は実測後確定。
### 6.4 受入追加
LAY-D01 既定寸法と比率確認。LAY-D02 viewport変更で主要操作保持。LAY-D03 drawerで本文下限維持。LAY-D04 再起動でタブ/位置復元。LAY-D05 破損設定を安全に回復。LAY-D06 異project復元禁止。
