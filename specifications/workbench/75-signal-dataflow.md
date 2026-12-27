# 75 信号・データフロー追跡 v0.14

## 1. 範囲
P1。07/21/23を補完。MVP範囲は11を優先。

## 2. 機能・操作要求
instance、slice、driver/load、条件、FF境界を保持。構造依存と動的伝搬を区別。上流下流を段階展開、元回路図配置維持、選択経路のみ強調。

## 3. 状態契約
project/snapshot/profile/instance、stable ID、選択tokenを保持。表示状態と正本を分離。共通Viewerを再利用し、発光や常設右Inspectorを禁止。loading/ready/partial/error/staleを区別。失敗時は既存表示を保持し再試行可能。書込みは明示承認と版照合。

## 4. 受入
- GUI-75-01: 同名別instance、MUX条件、部分sliceを区別。
- GUI-75-02: 版変更・遅延応答で誤表示なし。
- GUI-75-03: 原文と関連成果物へ双方向移動、履歴復元。
- GUI-75-04: 1280×720、1920×1080、2560×1440、ライト/ダーク、125%/150%で操作確認。
- GUI-75-05: 実fixture/API、DOM、選択ID、操作録画で評価。画像のみは不可。

## 5. 未決事項
正式型/API、詳細コンポーネント、性能測定、実ブラウザ試験は未実施。初稿。

## 6. 信号依存Viewer詳細（v0.21、M3以降）
### 6.1 データ
SignalPathQuery {snapshotId,profileId,instanceRef,signalRef,selection,direction,maxDepth,nodeBudget,includeControl,stopAtSequential}。selectionは89のEndpoint selection。PathEdge {dependencyRef,fromEndpoint,toEndpoint,kind,guardRefs,certainty,boundary,sourceSpans}。kind=data/control/connect/clock/reset。certainty=exact/conservative/unknown。構造依存と実測伝搬は別の結果型。
### 6.2 探索
89/92の逆索引からdriver/loadを辿る。bitMappingを使いsliceの重なる部分を伝搬候補として追跡。動的indexや未知幅は保守的に表示。visitedはinstance/signal/slice/direction、循環は明示。初期設定はFF/CDC境界で停止、ユーザーが次段を展開。MUX guardは条件として表示し、実際に選択された入力と断定しない。
### 6.3 画面
元の階層回路図を固定し、選択経路だけを低彩度の補助強調で表示。既存図にないendpointは未対応として一覧に出し、架空配線を描かない。左右比較の一方でRTL参照、もう一方で回路図/仕様。階層移動時はparent pathと選択を保持。既存図エディタへの接続は95の契約確定後。
### 6.4 受入追加
FLOW-D01 同名別instanceを分離。FLOW-D02 部分sliceと逆方向添字。FLOW-D03 MUX guardと動的indexの不確実性。FLOW-D04 FF境界の停止/展開。FLOW-D05 循環で停止。FLOW-D06 元図配置・配線不変。
