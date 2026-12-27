# 69 RTLコードビューワー詳細 v0.14

## 1. 範囲
P0。07/21/23を補完。MVP範囲は11を優先。

## 2. 機能・操作要求
全文、行番号、syntax、fold、検索、定義・参照ジャンプ。instanceとmodule定義、マクロ原文と展開後を区別。通常クリックはtrace、Ctrl+クリックは定義。

## 3. 状態契約
project/snapshot/profile/instance、stable ID、選択tokenを保持。表示状態と正本を分離。共通Viewerを再利用し、発光や常設右Inspectorを禁止。loading/ready/partial/error/staleを区別。失敗時は既存表示を保持し再試行可能。書込みは明示承認と版照合。

## 4. 受入
- GUI-69-01: 日本語コメント、CRLF、長行、同名別scopeで範囲一致。
- GUI-69-02: 版変更・遅延応答で誤表示なし。
- GUI-69-03: 原文と関連成果物へ双方向移動、履歴復元。
- GUI-69-04: 1280×720、1920×1080、2560×1440、ライト/ダーク、125%/150%で操作確認。
- GUI-69-05: 実fixture/API、DOM、選択ID、操作録画で評価。画像のみは不可。

## 5. 未決事項
正式型/API、詳細コンポーネント、性能測定、実ブラウザ試験は未実施。初稿。

## 6. コードViewer詳細（v0.21）
### 6.1 部品
SourceCodeView（read-only）、CodeToolbar（ファイル、版、profile、scope、解析level）、TraceGutter（件数・状態・role）、SymbolPopup（定義/参照）、SourceLocationBar（行/列、アンカー順番）。RTL/UVM/SVAで共通Viewerを使う。Monacoは候補でDEV-001の評価後に確定。全文閲覧を基本とし、集中モードも原ファイルの範囲参照。
### 6.2 座標・描画
SourceSpanは13/19のbyte offset、1-based Unicode code point行列、end exclusiveを使用。表示EditorのUTF-16列に変換する。BOM/CRLF/絵文字/タブを含む原文のbyte境界から逆引き。折返し行は論理行番号を変えない。primary/secondary/searchの装飾は別レイヤ、重複はprimary優先とgutter件数。折畳内にrevealすると必要最小限展開、画面内なら移動なし。範囲不正はdiagnosticで、最寄り行へ飛ばさない。
### 6.3 クリック・追従
gutter markerは関連候補一覧、明示範囲選択は重なるanchor一覧。Ctrl+clickは定義、利用不能なら理由表示。L1で構文範囲のみ、L3のinstance/parameter値を捏造しない。同名scopeはqualified nameとinstance pathを表示。macro定義/呼出/展開は別タブまたは関連一覧で原文へ。展開テキストを編集可能な原文に見せない。旧版表示に現行の装飾を適用しない。
### 6.4 受入追加
CODE-D01 Unicode/CRLF/BOMの範囲往復一致。CODE-D02 非連続3anchorの次/前。CODE-D03 fold中のreveal。CODE-D04 L1でL3表示なし。CODE-D05 macro原文位置の区別。CODE-D06 解決不能spanで誤ジャンプなし。
