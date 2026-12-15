# 73 FSMビジュアルエディタ v0.14

## 1. 範囲
P1。07/21/23を補完。MVP範囲は11を優先。

## 2. 機能・操作要求
状態遷移図と遷移表を同一IDで同期。guard、priority、action、保持を表示。配置変更と意味変更を分離。guard編集はdraft。

## 3. 状態契約
project/snapshot/profile/instance、stable ID、選択tokenを保持。表示状態と正本を分離。共通Viewerを再利用し、発光や常設右Inspectorを禁止。loading/ready/partial/error/staleを区別。失敗時は既存表示を保持し再試行可能。書込みは明示承認と版照合。

## 4. 受入
- GUI-73-01: 同時イベント優先不足を表示、配置変更でID維持。
- GUI-73-02: 版変更・遅延応答で誤表示なし。
- GUI-73-03: 原文と関連成果物へ双方向移動、履歴復元。
- GUI-73-04: 1280×720、1920×1080、2560×1440、ライト/ダーク、125%/150%で操作確認。
- GUI-73-05: 実fixture/API、DOM、選択ID、操作録画で評価。画像のみは不可。

## 5. 未決事項
正式型/API、詳細コンポーネント、性能測定、実ブラウザ試験は未実施。初稿。

## 6. FSM画面詳細（v0.21、後続）
### 6.1 構成・データ
FSMViewは41のFSM/Transitionを入力とし、状態遷移図、遷移表、原文比較を切替。FsmLayout {fsmRef,layoutRevision,nodePositions,edgeRoutes,viewport}は意味正本と別保存。StateはID、label、符号、初期/終端属性、根拠。TransitionはID、from/to、guard、priority、action、時点、根拠。unknownをdefault遷移に補完しない。
### 6.2 描画・操作
stateは短いラベル、edgeはguard要約とID、自己ループを明示。詳細guard/actionは選択時に表へ。複数edgeは方向と選択番号で区別。ドラッグ移動、整列、zoom/panはlayoutのみ更新。state/edge選択で表と左右比較を同期。意味編集はdraftモードのみ、削除前に参照影響を表示。初期状態未定、guard重複、優先なし、遷移穴、到達性未判定を別診断。判定はCore/solverに委譲。
### 6.3 受入追加
FSMUI-D01 自己ループと別edge区別。FSMUI-D02 layout変更で意味digest不変。FSMUI-D03 guard変更はdraft。FSMUI-D04 優先不足を自動解決しない。FSMUI-D05 到達不能と未判定を区別。FSMUI-D06 表と図と原文のID一致。
