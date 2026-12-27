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

## 6. Transaction画面詳細（v0.21、後続）
### 6.1 時間モデル
TimelineEvent {id,transactionRef,instanceRef,domainRef,eventKind,localEdge?,phase?,absoluteTime?,artifactRef?,origin}。eventKind=request/accept/start/complete/response/stall/retry/abort/reset。origin=expected/observed/solver_candidate。絶対時刻は整数tickと単位/基準を保持。異domainのlocalEdgeを直接比較しない。区間は開始/終了イベント参照、未完了はopen_end。
### 6.2 レイアウト・操作
上部にrun/profile/filter/時刻軸。縦laneはinstance→channel→transaction、横軸はcycleまたは共通時刻。期待、実測、solver由来を別laneで表示。受理点はmarker、実行中は区間、stallは区別したパターン。ズーム、pan、cursor、ID検索、区間選択、lane折畳を提供。長い時系列は可視範囲のみ取得し、dump gapを連続線で埋めない。
選択イベントから仕様、RTL、パタン、実測波形へ移動。順序違反は51/64の判定結果を表示し、UIが異IDの逆順を一律FAILにしない。reset中断・応答なし・未観測を分離。
### 6.3 受入追加
TIME-D01 VALID提示とacceptを区別。TIME-D02 異domainのlocalEdge誤同期なし。TIME-D03 open_endと欠落観測を区別。TIME-D04 期待/実測のprovenance分離。TIME-D05 同ID順序違反と異ID合法逆順。TIME-D06 区間取得とgap表示。
