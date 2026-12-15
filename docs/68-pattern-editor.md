# 68 検証パタン作成エディタ v0.14

## 1. 範囲
P0。07/21/23を補完。MVP範囲は11を優先。

## 2. 機能・操作要求
刺激と期待を横並び編集。前提、domain、時点、観測点、義務参照を個別入力。step追加・複製・並べ替え。未定義期待はTBD。

## 3. 状態契約
project/snapshot/profile/instance、stable ID、選択tokenを保持。表示状態と正本を分離。共通Viewerを再利用し、発光や常設右Inspectorを禁止。loading/ready/partial/error/staleを区別。失敗時は既存表示を保持し再試行可能。書込みは明示承認と版照合。

## 4. 受入
- GUI-68-01: Full同時read/writeとreadなしを区別。
- GUI-68-02: 版変更・遅延応答で誤表示なし。
- GUI-68-03: 原文と関連成果物へ双方向移動、履歴復元。
- GUI-68-04: 1280×720、1920×1080、2560×1440、ライト/ダーク、125%/150%で操作確認。
- GUI-68-05: 実fixture/API、DOM、選択ID、操作録画で評価。画像のみは不可。

## 5. 未決事項
正式型/API、詳細コンポーネント、性能測定、実ブラウザ試験は未実施。初稿。

## 6. 検証パタン編集詳細（v0.21）
M2では既存09/19に従うsidecar draftとレビューを提供。高機能な並行刺激・実行コード生成は後続。MVP範囲追加の判断は11を優先。
### 6.1 レイアウト
左は仕様原文、右はPatternEditor。右上にID/観点/profile/method/承認状態、前提の折畳表。中央は刺激表（step ID、event、action、repeat）と期待表（checkpoint ID、刺激参照、時点、期待、観測、義務、checker状態）の対応表示。右下は選択行の詳細。フィールド単位で原文・SVAへ移動。入力中に左を自動スクロールさせない。
### 6.2 編集契約
PatternDraftは19のVerificationPatternをbaseにした変更差分とexpectedRevisionを持つ。新規step/checkpoint IDはCoreが発行し、行順とは独立。複製は新ID、並べ替えは元ID維持。checkpointのstimulusRefは同一Patternの既存stepへ。削除前にcheckpoint、Trace、Evidence参照を列挙し、参照が残る場合は削除禁止または明示再割当draft。過去証跡は削除しない。
TBDはdraft側の未決フィールドとして記録し、09/19の正式期待値が未入力なら検査不合格。reset・domain・sample/postは自由記述と型付き欄を混同しない。観測点の存在とcheckerリンクの承認を別表示。
### 6.3 操作
組合せ表からdraft作成時はcase/expectation IDと原文参照を保存。選択行の追加、複製、上下移動、削除、関連義務表示をcommandとして提供。保存時にVP-001/002と参照検査。レビューは原文、刺激、期待、観測、根拠、変更差分を確認。実行ボタンはM2必須ではない。
### 6.4 受入追加
PAT-D01 Full同時とreadなしのoccupancy期待を区別。PAT-D02 並べ替えでID不変。PAT-D03 参照中step削除拒否。PAT-D04 期待TBDで承認不可。PAT-D05 組合せcaseへの逆引き。PAT-D06 旧証跡を変更後checkpointへ自動適用しない。
