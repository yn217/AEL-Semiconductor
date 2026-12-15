# 74 Transactionタイムライン v0.14

## 1. 範囲
P1。07/21/23を補完。MVP範囲は11を優先。

## 2. 機能・操作要求
request/accept/complete/responseを別event。ID、domain、stall、retry、in-flightを表示。期待と実測は別lane。zoom、filter、cursor、重複区間選択。異domain共通cycle禁止。

## 3. 状態契約
project/snapshot/profile/instance、stable ID、選択tokenを保持。表示状態と正本を分離。共通Viewerを再利用し、発光や常設右Inspectorを禁止。loading/ready/partial/error/staleを区別。失敗時は既存表示を保持し再試行可能。書込みは明示承認と版照合。

## 4. 受入
- GUI-74-01: 異ID逆順と同ID順序違反、reset中断を区別。
- GUI-74-02: 版変更・遅延応答で誤表示なし。
- GUI-74-03: 原文と関連成果物へ双方向移動、履歴復元。
- GUI-74-04: 1280×720、1920×1080、2560×1440、ライト/ダーク、125%/150%で操作確認。
- GUI-74-05: 実fixture/API、DOM、選択ID、操作録画で評価。画像のみは不可。

## 5. 未決事項
正式型/API、詳細コンポーネント、性能測定、実ブラウザ試験は未実施。初稿。
