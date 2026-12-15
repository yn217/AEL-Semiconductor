# 72 検証Coverage Dashboard v0.14

## 1. 範囲
P0。07/21/23を補完。MVP範囲は11を優先。

## 2. 機能・操作要求
計画、実装リンク、実行、PASS、測定coverageを別指標。IP/profile別分母、除外、unknownを表示。指標から未達義務、checkpoint、原文へ。

## 3. 状態契約
project/snapshot/profile/instance、stable ID、選択tokenを保持。表示状態と正本を分離。共通Viewerを再利用し、発光や常設右Inspectorを禁止。loading/ready/partial/error/staleを区別。失敗時は既存表示を保持し再試行可能。書込みは明示承認と版照合。

## 4. 受入
- GUI-72-01: 分母不明なら率なし、旧PASSとDEMO除外。
- GUI-72-02: 版変更・遅延応答で誤表示なし。
- GUI-72-03: 原文と関連成果物へ双方向移動、履歴復元。
- GUI-72-04: 1280×720、1920×1080、2560×1440、ライト/ダーク、125%/150%で操作確認。
- GUI-72-05: 実fixture/API、DOM、選択ID、操作録画で評価。画像のみは不可。

## 5. 未決事項
正式型/API、詳細コンポーネント、性能測定、実ブラウザ試験は未実施。初稿。
