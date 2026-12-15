# 78 GUI操作・アクセシビリティ v0.14

## 1. 範囲
P1。07/21/23を補完。MVP範囲は11を優先。

## 2. 機能・操作要求
キーボード、ARIA、focus、IME、拡大。通常文字4.5:1、必要な非文字境界3:1目標。検索、次/前関連、履歴、分割線調整、ESCでfocus復帰。

## 3. 状態契約
project/snapshot/profile/instance、stable ID、選択tokenを保持。表示状態と正本を分離。共通Viewerを再利用し、発光や常設右Inspectorを禁止。loading/ready/partial/error/staleを区別。失敗時は既存表示を保持し再試行可能。書込みは明示承認と版照合。

## 4. 受入
- GUI-78-01: 100/125/150%、ライト/ダーク、キーボードのみで比較操作。
- GUI-78-02: 版変更・遅延応答で誤表示なし。
- GUI-78-03: 原文と関連成果物へ双方向移動、履歴復元。
- GUI-78-04: 1280×720、1920×1080、2560×1440、ライト/ダーク、125%/150%で操作確認。
- GUI-78-05: 実fixture/API、DOM、選択ID、操作録画で評価。画像のみは不可。

## 5. 未決事項
正式型/API、詳細コンポーネント、性能測定、実ブラウザ試験は未実施。初稿。

## 6. 操作体系・アクセシビリティ詳細（v0.21）
### 6.1 CommandRegistry
Command {id,label,scope,enabledPredicate,execute,defaultBinding?,ariaLabel}。メニュー/toolbar/キーボードは同じcommandを呼ぶ。提案既定: Ctrl+Shift+F=全体検索（ブラウザ/OS競合は設定変更可）、F8/Shift+F8=次/前関連（03を優先、競合確認と変更可能性を試験）、Esc=最前面popup閉鎖、Tab/Shift+Tab=focus移動。予約キー、IME composition、入力欄内の通常編集を横取りしない。ユーザー変更はproject外の個人設定。
### 6.2 Focus・ARIA
pane tabはtablist/tab/tabpanel、gridは行列と選択状態、treeは展開状態、separatorは現在比率と矢印キー操作を提供。実装ライブラリの標準操作を優先。popup閉鎖で呼出元focusへ。dialogのみfocus trap、通常drawerはtrapなし。遅延取得完了時に勝手にfocus移動しない。live regionは重要な選択/エラー/件数変更を過剰通知しない。Canvasビューは表による等価操作を用意。
### 6.3 視認性
23の色tokenを使用し通常文字4.5:1、必要非文字3:1目標を実測。青=trace、琥珀=要確認、赤=FAIL、緑=実行PASSを文字/記号と併用。primary/secondary/searchの区別は色以外のマーカーも使用。100/125/150%で日本語、長い識別子、複数タブを確認。横スクロールはコード・表内部に限定。発光、過度な装飾、動く背景は禁止。
### 6.4 受入追加
A11Y-D01 キーボードだけで検索→仕様→RTL→次関連→戻る。A11Y-D02 Escでfocus復帰。A11Y-D03 IME中にcommand誤発火なし。A11Y-D04 divider操作可能。A11Y-D05 色なしでも状態識別。A11Y-D06 拡大と両テーマ実測。A11Y-D07 screen readerで表・タブ・エラー確認。
