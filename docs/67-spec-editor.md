# 67 仕様書作成エディタ v0.14

## 1. 範囲
P0。07/21/23を補完。MVP範囲は11を優先。

## 2. 機能・操作要求
原文・Markdown・要求構造を切替。段落・表セルの安定IDを保持。原本は読取専用。draft、差分、承認、undo/redo、digest競合を管理。

## 3. 状態契約
project/snapshot/profile/instance、stable ID、選択tokenを保持。表示状態と正本を分離。共通Viewerを再利用し、発光や常設右Inspectorを禁止。loading/ready/partial/error/staleを区別。失敗時は既存表示を保持し再試行可能。書込みは明示承認と版照合。

## 4. 受入
- GUI-67-01: 表セル編集で無関係な章のIDを変えない。
- GUI-67-02: 版変更・遅延応答で誤表示なし。
- GUI-67-03: 原文と関連成果物へ双方向移動、履歴復元。
- GUI-67-04: 1280×720、1920×1080、2560×1440、ライト/ダーク、125%/150%で操作確認。
- GUI-67-05: 実fixture/API、DOM、選択ID、操作録画で評価。画像のみは不可。

## 5. 未決事項
正式型/API、詳細コンポーネント、性能測定、実ブラウザ試験は未実施。初稿。

## 6. 画面・編集トランザクション詳細（v0.21）
MVPの原文read-onlyと要求sidecar候補作成（08/26）を維持。原文編集は後続機能として扱う。取り込み原本（PDF/Word等）を直接編集しない。
### 6.1 画面構成
SpecEditorShellは共通CompareWorkspace内のViewer。上部に原文/Markdown/要求構造タブ、版、編集可否、Draft状態。左に連続原文、右にRTL/検証パタンまたは差分。編集時のみ局所toolbar（追加、削除、undo、redo、検査、差分確認）。常設Inspectorなし。章選択はNavigator、表セル選択はgutterとSourceMapから行う。表示用Markdownの位置を正本のbyte spanへ戻せない要素は編集不可。
### 6.2 データ
EditorDraft {draftId,artifactId,baseSnapshotId,baseDigest,revision,operations[],diagnostics[],status}。EditOperation {id,kind,targetAnchorRef,expectedOldDigest,range?,replacement?,affectedEntityRefs[]}。kind=replace_span/insert_before/insert_after/delete_span/sidecar_update。byte範囲はend exclusive。重複範囲の一括編集は拒否。draftの一時IDは承認済みIDと別namespace。表の行移動は既存anchor IDを維持できるか再解決し、曖昧なら手動確認。
### 6.3 操作・状態
read_only→editing→dirty→validating→review_ready→submitted。検査失敗はdirtyへ戻り、409はconflict。明示破棄はdiscarded。draft保存は正本変更ではない。undo/redoは操作単位、IME composition中は確定までまとめる。draftを閉じる際は保存/破棄/取消を選択。差分画面は旧文と候補、影響する要求/anchor/パタンを表示。原本digest変化時は旧版との三者差分を提示し自動merge禁止。承認とGitレビューは08/30に従う。
### 6.4 受入追加
ED-D01 読取専用原本に書き込めない。ED-D02 表セル変更で別章ID維持。ED-D03 日本語IMEのundoが途中文字を残さない。ED-D04 競合時に正本不変。ED-D05 dirtyタブ閉鎖の取消で入力保持。ED-D06 draftから正本変更前の差分・影響を確認。
