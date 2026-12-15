# Workbench GUI横断実装契約 v0.21
07/21/23を優先する補足。67〜78の詳細設計を個別実装へ分割する。画面名とcomponent名は提案、技術スタックはDEV-001で確定。
## 1. UI構造
```
AppShell
  ProjectContextBar
  Navigator
  CompareWorkspace
    PaneHeader / TraceBar
    ViewerHost (SpecDocumentView / SourceCodeView / PatternView / EvidenceView)
  ReviewDrawer
  StatusBar
```
決定表・動作組合せは33/34の専用画面を利用。専用グラフ/FSM/Transaction/信号追跡は後続。新機能のために左右比較を置換しない。
## 2. 画面遷移
WB-01→WB-02（project open、snapshot固定）。WB-02↔WB-03/04/05（選択ID・履歴共有）。組合せ表のセル→WB-02の原文/RTL/パタン、戻るとセル・フィルタ復元。WB-05→review draft→明示承認→再索引→旧版と現行を区別。WB-06〜08はM3。MVPの画面IDを再採番しない。
## 3. 共通非同期契約
ContextStore、WorkspaceStore、SelectionStore、DataCache、ReviewDraftStoreを21の境界で保持。状態更新はcommandとreducer/同等機構を経由。DataCache keyはproject/snapshot/profile/resource/params。要求開始時にtokenとepochを記録。responseは両方とcontext一致時のみ選択反映。通信切断でキャッシュ閲覧を維持し書込み禁止。
## 4. DEV対応
|DEV|GUI詳細|
|---|---|
|002|77/78 Shell・寸法・theme|
|004|70/77 選択・履歴・保存|
|005|67 read-only・69 原文/span|
|006|68 パタン表示・SVA|
|013|21/70 実API接続|
|014|72 M2集計|
|015|76の既存Review操作（コメント機能は後続）|
|019/020|33〜36 組合せ・gap|
|017|78・実ブラウザE2E|
## 5. 合格証跡
実操作ごとの初期context、操作列、選択ID、原文span、scroll、最終DOM、API応答、スクリーンショットを保存。1280×720/1920×1080/2560×1440、両theme、125/150%で評価。例示の状態遷移は試験設計であり実行結果ではない。暫定shortcut/保存方式/graph予算は検証後確定。既存MVPの範囲変更なし。
