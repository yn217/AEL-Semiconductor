# UX-R3 Workbench 操作グループ・メニュー・リボン詳細仕様（候補）
[UX-R2](workbench-task-centered-redesign-v1.md)、[03](03-workbench.md)、[07](07-workbench-interaction-detail.md)の補足。機能追加ごとにボタンを無造作に配置することを禁止。正式採用前の候補。
## 1 操作階層
global header=project/revision/profile/search。menu=ファイル/編集/表示/ツール/ヘルプ。work tabs=仕様確認/検証計画/仕様漏れ探索/検証結果/変更レビュー。ribbon=現在modeの操作。navigator tabs=仕様/階層/ファイル/検証。document tabs=開いた成果物。pane toolbar=当該paneの検索/表示/固定。dock tabs=関連箇所/検証パタン/証跡/AI判断。タブは表示対象を切替、コマンドは操作を実行する。両者を混同しない。
## 2 メニュー
ファイル: 開く/最近/閉じる/出力。編集: コピー/選択/許可された編集のUndo/Redo。表示: 左右/上下/3pane、navigator、dock右/下/閉、テーマ、拡大。ツール: 索引更新、解析、外部連携、設定。ヘルプ: 操作ガイド、ショートカット、版。未実装コマンドは有効に見せない。書込・外部送信は明示操作。
## 3 リボン構成
|mode|順序付きグループ（コマンド）|
|---|---|
|仕様確認|移動（戻る/進む）、比較（左右/上下/交換）、関連付け（関連箇所/追従/リンク下書き）、レビュー（候補確認/不足登録）、補助表示（パタン/証跡/AI判断）|
|検証計画|移動、対象（要求/義務/観点）、パタン（追加候補/期待値/刺激）、実装対応（SVA/UVM/checker）、レビュー（不足/承認候補）、補助表示|
|仕様漏れ探索|移動、探索対象（IP/profile）、条件（軸/値/制約）、探索（決定表/動作組合せ/停止）、分類（未定義/矛盾/対象外候補）、根拠|
|検証結果|移動、対象（run/構成/seed）、絞込（FAIL/未実施/旧版）、比較（期待/実測/差分）、証跡（ログ/波形）、レビュー|
|変更レビュー|移動、版（旧/新）、差分（前/次）、影響（要求/RTL/パタン）、再評価（候補/保留）、証跡|
共通groupの順序と位置を可能な限り固定。各groupは見出し、縦区切り、同系操作のみ。主操作は最大1個を強調。承認は根拠確認後のみ。アイコンだけで意味が不明な操作を禁止。関連線を維持。
## 4 レイアウト候補
1920x1080: global32/menu28/work tabs32/ribbon76/footer26 CSS px。ribbon折畳時はwork tabsを残し、選択tab再クリックまたは明示ボタンで展開。本文の縦領域を優先。group間12px、内部4–8px、button hit area最低28px、主要操作32px。UI13px以上。発光/巨大カード禁止。1280幅ではgroup単位でoverflowへ移動、順序保持、個別buttonをランダムに隠さない。狭幅で全文字を縮小しない。overflowにgroup名と状態を保持。既存03/07の高さとの差は正式採否事項。
## 5 コマンド登録
CommandDescriptor候補: commandId,label,groupId,scope(global/workspace/pane/selection),allowedModes,requiredCapability,visibleWhen,enabledWhen,disabledReason,shortcut,handlerId,confirmationPolicy。menu/ribbon/context menu/shortcutは同一commandIdを参照し、実行条件・状態を共有。UIの各所で独自handlerを増殖させない。selection不一致、旧snapshot、権限不足、処理中を区別。頻繁に使う共通操作のみ複数入口を許す。context menuは対象固有操作のみ、必須操作の唯一の入口にしない。
## 6 状態
mode変更でribbonのみ更新、文書選択を勝手に変更しない。pane focusによりpane操作対象を明示。disabled理由をtooltipとkeyboardで参照可能。処理中は該当groupに進捗/停止、他の読取を妨げない。破壊操作は対象・版を確認。AI結果はdockで表示、API必須としない。右/下dock切替で選択維持。
## 7 受入候補
RIB-01 menu分類、02 mode別group、03 共通group順序、04 commandId共有、05 disabled理由、06 pane scope、07 旧版拒否、08 overflow group維持、09 ribbon折畳復元、10 keyboard操作、11 context menu重複制御、12 1280/1920/2560幅、13 125/150% zoom、14 関連線維持、15 dock右下切替、16 初見操作観察、17 誤承認防止、18 未実装表示。実fixtureと実ブラウザで試験、画像のみで合格にしない。既存性能目標維持。全件未実行。
## 8 実装順
command registry→menu/work tabs→ribbon group/overflow→pane/dock toolbar整理→既存操作移設→実ブラウザ試験。旧ボタンは同等操作の移設確認後に除去。機能の削除を意味しない。製品実装未済。
