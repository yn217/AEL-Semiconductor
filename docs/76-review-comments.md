# 76 レビュー・コメント画面 v0.14

## 1. 範囲
P1。07/21/23を補完。MVP範囲は11を優先。

## 2. 機能・操作要求
anchor、snapshot、担当、状態、履歴を保持。比較を維持したdrawerで指摘・返信・解決・再開。コメントと承認を分離、競合時差分確認。

## 3. 状態契約
project/snapshot/profile/instance、stable ID、選択tokenを保持。表示状態と正本を分離。共通Viewerを再利用し、発光や常設右Inspectorを禁止。loading/ready/partial/error/staleを区別。失敗時は既存表示を保持し再試行可能。書込みは明示承認と版照合。

## 4. 受入
- GUI-76-01: 旧版コメントを無断移動せず、解決をPASSにしない。
- GUI-76-02: 版変更・遅延応答で誤表示なし。
- GUI-76-03: 原文と関連成果物へ双方向移動、履歴復元。
- GUI-76-04: 1280×720、1920×1080、2560×1440、ライト/ダーク、125%/150%で操作確認。
- GUI-76-05: 実fixture/API、DOM、選択ID、操作録画で評価。画像のみは不可。

## 5. 未決事項
正式型/API、詳細コンポーネント、性能測定、実ブラウザ試験は未実施。初稿。

## 6. レビュー・コメント詳細（v0.21）
M2のTrace/Gap承認は30/36/19を維持。汎用コメントスレッドは後続候補。
### 6.1 型と画面
ReviewThread {id,revision,baseSnapshotId,profileId,targetRefs,anchorRefs,assignee?,status,comments[],historyRefs}。Comment {id,actorId,createdAt,body,replyTo?,revision,editedAt?}。Thread status=open/resolved/stale/reopened。コメントの解決は既存Review承認と別。原文左右比較を維持し、下部Drawer内に指摘・根拠・返信・履歴を表示。Markdownを安全に描画し外部画像自動取得禁止。
### 6.2 操作・異常
選択anchorからスレッド作成、返信、解決（理由必須）、再開。投稿はexpectedRevisionを照合し409で再読込と未送信文保持。編集は履歴に旧文を残す。削除は既存権限と監査規約を要する（物理削除は未決）。snapshot変更で旧anchorを自動移動せず、再アンカー候補と差分を表示。Review承認ボタンは既存Review APIのみを使用。
### 6.3 受入追加
COMM-D01 コメント解決で承認/PASS変化なし。COMM-D02 409で入力保持。COMM-D03 stale anchorの無断再配置なし。COMM-D04 再開履歴保持。COMM-D05 悪意あるMarkdownを実行しない。COMM-D06 Drawer開閉で比較位置不変。
