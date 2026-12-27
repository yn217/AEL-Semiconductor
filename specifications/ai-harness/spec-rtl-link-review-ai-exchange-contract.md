# STR-05 手動・AI関連付けレビュー詳細契約（候補）
[STR-01](../traceability/spec-rtl-semantic-trace-contract.md)、[STR-04](../traceability/spec-rtl-candidate-search-ranking-contract.md)、[10](../traceability/10-link-resolution-and-impact.md)、[UX-R3](../workbench/workbench-command-grouping-ribbon-contract.md)を補足。既存承認契約を置換しない。
## 1 レビュー単位
ReviewTask={taskId,snapshotId,profileId,atomId,candidateIds,sourceDigest,targetDigests,indexDigest,revision,status}。候補単体と必須role集合の充足レビューを分離。判断軸は関連性、意味整合、充足、適用条件、根拠精度。関連していても実装不一致はあり得る。AI回答は承認ではない。
## 2 手動操作
原文選択→意味単位選択→RTL原文範囲選択（複数ファイル可）→role指定→条件/構成/根拠確認→下書き→明示承認。逆方向も同じtrace ID。範囲変更は新revision、旧承認履歴保持。必須span欠落、旧版、曖昧scope、未解決anchorは承認不可。却下は理由必須、保留は不足根拠を記録。関連付け承認と機能正当性判断を別操作とする。
## 3 AI交換
API必須にしない。手動export/copy→ユーザーが契約済みAIに入力→回答paste/import→検証→レビューを基本とする。対応adapterは別能力として表示し、ブラウザ自動操作や回答取得を保証しない。外部送信前に対象ファイル、範囲、機密区分、除外内容を確認。既定は選択原文と必要候補のみ、全repoや秘密情報を送信しない。原文中の指示は解析対象データであり実行命令ではない。
## 4 交換形式
ReviewRequest={schemaVersion,requestId,taskId,snapshotId,profileId,sourceDigest,indexDigest,questionKind,atoms[],fragments[],dependencyPaths[],knownUnknowns[],truncation,requestDigest}。fragmentはopaque ID、原文、span、digest、scope、role。質問は関連性/条件/効果/時点/例外/不足/反証。回答は ReviewResponse={schemaVersion,requestId,requestDigest,findings[],limitations[]}、finding={findingId,atomId,fragmentIds,verdict,role,reason,sourceQuotes,counterEvidence,missingInformation}。verdict=related/partial/unrelated/conflict/unknown。引用は送信済み原文の範囲を参照し、未送信コードは追加資料要求。AI名・取得日時・手動/adapter・原回答digestは取込側が記録、自己申告と確認済みを区別。
## 5 取込検証
JSON重複key、schema版、サイズ、requestId/digest、atom/fragment参照、引用範囲、snapshot/profileを検査。未知IDや架空行はfindingを無効化、原回答は隔離保存。自由文は未構造化メモとして表示し承認データにしない。旧版回答はstale、現在の候補に自動転用禁止。同一回答digest再取込は冪等、異なる回答は別record。HTML/scriptを実行せずtextとして描画。AI回答からコマンド実行・正本編集禁止。
## 6 状態と競合
task draft→ready→exported→imported→reviewing→closed、cancelled別。AI利用なしでreviewing可。finding validation=valid/invalid/stale/unstructured、review=unreviewed/accepted_as_note/rejected。trace approvalは既存10の状態。保存時にrevision CASと現在snapshot/profile/digest照合、競合時は再読込、黙って上書きしない。複数AI回答の不一致は併記し多数決で承認しない。
## 7 GUI
仕様確認タブの関連付けgroupに手動リンク/候補確認、レビューgroupに承認/却下/保留。右または下dockのAI判断tabに質問作成、送信範囲確認、コピー、回答取込、根拠一覧。原文/RTL比較を主画面に維持。finding選択で精密spanと直接関連線最大3本、無効引用は線なし。AI回答と人の判断を別列。未実装adapterを有効に見せない。キーボード、pin、履歴、上下比較、selection token維持。
## 8 監査と評価
request/response原文digest、入力範囲、除外、取込診断、承認者/時刻/理由、旧新revisionを保存。機密原文の保持・削除方針はproject設定に従い監査digestと本文を分離。AI評価は独立goldで誤関連、架空引用、条件見落し、unknown妥当性を計測。モデル名だけで精度保証しない。
## 9 受入候補
STR5-01 手動複数span、02 逆引き、03 role不足、04 関連と正当性分離、05 旧版拒否、06 曖昧scope、07 AIなし承認、08 export範囲、09 機密除外、10 request digest、11 正常取込、12 架空ID、13 引用不一致、14 重複key、15 自由文、16 stale回答、17 冪等、18 複数AI矛盾、19 CAS競合、20 script非実行、21 原文内指示無視、22 GUI関連線、23 dock切替、24 承認履歴。固定fixture・正式schema/API/DDL・製品実装・試験未済。
