# 71 トレースグラフ v0.14

## 1. 範囲
P0。07/21/23を補完。MVP範囲は11を優先。

## 2. 機能・操作要求
要求・RTL・パタン・証跡の多対多関係。直接/間接、role、承認、版を区別。近傍展開、深さfilter、visited IDで循環停止。回路図とは別ビュー、全線常時表示禁止。

## 3. 状態契約
project/snapshot/profile/instance、stable ID、選択tokenを保持。表示状態と正本を分離。共通Viewerを再利用し、発光や常設右Inspectorを禁止。loading/ready/partial/error/staleを区別。失敗時は既存表示を保持し再試行可能。書込みは明示承認と版照合。

## 4. 受入
- GUI-71-01: 共有checkerと循環リンクから両原文へ移動。
- GUI-71-02: 版変更・遅延応答で誤表示なし。
- GUI-71-03: 原文と関連成果物へ双方向移動、履歴復元。
- GUI-71-04: 1280×720、1920×1080、2560×1440、ライト/ダーク、125%/150%で操作確認。
- GUI-71-05: 実fixture/API、DOM、選択ID、操作録画で評価。画像のみは不可。

## 5. 未決事項
正式型/API、詳細コンポーネント、性能測定、実ブラウザ試験は未実施。初稿。

## 6. 関係グラフ詳細（v0.21、後続候補）
M2のTraceMatrix/TraceBarは既存11の範囲。専用グラフCanvasは後続とし、物理回路図ではない。
### 6.1 データ
TraceGraphQuery {snapshotId,profileId,rootRefs,direction,relationKinds,reviewStates,maxDepth,nodeBudget,cursor?}。GraphNode {entityRef,fieldRef?,kind,label,quality}、GraphEdge {traceId,from,to,relation,role,reviewState,resolutionState,direct}。推定経路はedge列として返し、存在しない直接Traceを作らない。候補やstaleを承認済みと同色にしない。
### 6.2 探索・描画
BFSでrootから近傍を展開し、visitedはnode identity、edgeはtraceIdで重複除去。循環edgeを削除せず表示候補として保持。初期depth=1、nodeBudget=100の提案値。超過は残数/partialを表示。間接経路は選択時だけ強調。レイアウトは種類別レーン（仕様、RTL、検証、証跡）を候補とし、ノード並びは安定順。回路図をこのレイアウトに変更しない。Canvasと等価な表ビューを提供。
### 6.3 操作
node選択→関連原文、edge選択→両端比較、expand→近傍追加。折畳/フィルタ変更は元の選択を保持または非表示を明示。戻ると展開状態・pan/zoomを復元。承認操作はReviewDrawerへ委譲。
### 6.4 受入追加
GRAPH-D01 循環で停止、edge保持。GRAPH-D02 共有checkerの重複nodeなし。GRAPH-D03 間接関係を直接にしない。GRAPH-D04 予算超過をpartial表示。GRAPH-D05 edgeから原文双方向移動。GRAPH-D06 キーボードで等価表を操作。
