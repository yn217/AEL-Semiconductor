# v0.96 M2 共通エラー・診断・異常時表示契約

状態: 正式化候補 / 基準 main `3445c317ce1acc938f5b207b58b57a5fa375a686` / 2026-12-17。
対象: DEV-019/020、API-AT-01、DB-AT-01/02、WEB-AT-06/08、GREV-AT-04、M2-MODEL-06。既存の [20 API・索引・CLI](../integration/20-api-index-cli-contract.md)、[21 UIコンポーネント](21-workbench-component-contract.md)、[32 運用](../../docs/32-installation-and-operations.md)、[組合せAPI](../combination-analysis/combination-api-storage-contract.md)、[v0.94 公開復旧](../data-model/m2-request-publication-contract.md)、[v0.95 型付き参照](../data-model/m2-typed-reference-storage-contract.md) を統合する。既存 Schema/OpenAPI/DDL を改変しない。M0–M2 優先順位も維持する。AIドックの節は既定の後続拡張への接続規約である。

## 1. エラー、診断、評価、受付結果は分離する

|区分|意味・所有層|UI/保存|
|---|---|---|
|Request Error|リクエスト受付・構文・認可・競合・内部失敗。HTTPの成功/失敗|操作箇所のエラー。正本エラーと混同しない。既存 Error schema|
|Diagnostic|解析・モデル・アンカー・規則等の問題。severity と blocking は独立|診断一覧および原文位置。既存 Diagnostic schema。索引から再構築可能な診断と永続監査は別|
|CaseEvaluation / GapRecord|仕様期待の defined/undefined/unknown/conflict/needs_review、仕様不足の記録|評価セルと不足レビュー。API失敗を unknown に書き換えない|
|EvidenceRun|実行結果、鮮度、証跡|検証実行の合否。APIで200を受け取ってもPASSにしない|
|Operation outcome|正本公開・作業DBの実際の副作用と共通受付結果|v0.94 registry と下流の観測が所有。HTTP応答切断とは独立|
|AI Answer|質問に対する候補判断|実測や人の承認の代用不可。未取得・判断不能・不一致候補も区別|

既存 Error = {code, message, diagnosticId, retryable, details}。既存 Diagnostic の必須 ruleId, severity, message, blocking と任意 entityId, artifactId, span, profileId, waiverId は変更しない。Error.diagnosticId は認可された参照がない場合 null。Error.code は安定した機械判定用、メッセージは翻訳可能とする。診断 ruleId、DB diagnostic_id、HTTP code、operationId、requestId を同一 ID と見なさない。現行 Diagnostic の shape に diagnosticId を無断で追加しない。DB は snapshot と diagnostic_id を鍵とするため、詳細検索のレスポンスでのID受け渡し方法は正式APIレビューで解決する。

## 2. HTTP境界

[機械可読カタログ](../../tests/contracts/m2-error-catalog.json) の18 internal code は候補分類であり、既存実装のcode列挙を保証しない。既存13 path と M2追加14 path を区別する。

|条件|既存v1|M2追加|後続操作|
|---|---|---|---|
|不正引数、改竄cursor|400|400|入力修正・検索先頭再取得|
|セッション無効|401|401|安全な再認証。キャッシュ結果を再提示しない|
|存在を開示不可/不存在|404|404|同一公開 error code/message/details/null diagnosticId。詳細な拒否理由は内部のみ|
|対象は開示可能で操作権限なし|403が宣言された操作のみ403、それ以外404|403|権限確認。不存在との区別を許可範囲に限定|
|破棄snapshot|404|404|保持された版選択、必要なら再索引|
|project/profile/revision競合、requestId内容競合、旧cursor世代|409|409|同一版を選び直す、差分再確認、新操作を明示|
|必須参照kind・意味・モデル不正|422|422|対象修正。原文とdraftを保持|
|一時的未索引|500|503|読取りのみ再取得可能|
|索引障害|500|503|診断、同一正本世代から再構築|
|内部失敗/復旧要|500|500|診断、操作照合。書込みは盲目的に再送しない|
|受付済み結果未確定|500（既存shapeでの候補）|503|同一operationの照合。新規操作を発行しない|

HTTP status は対象 endpoint の既存 OpenAPI に宣言済みの値だけを使う候補。既存GETの一部には403がなく、全既存pathに503がないため、旧APIへ一律追加しない。既存20では操作禁止403を規定しており、GETの宣言との整合は正式レビューで解消する。scope mismatch は要求者に scope の存在開示権限がある場合のみ409。未知 code は安全な internal_failure に集約し、生例外を返さない。

優先順位: 通信・基本構文の受理 → セッション検査 → 対象の存在開示認可 → 操作認可 → scope/既存受付照合 → 競合・shape/意味 → readiness → 操作実行。具体的な複数不正入力の判定順はこの順を基本とし、既存受付の同一再送は現行認可と digest 照合後に過去の期待版を改めて新規操作として検査しない。認可未確定の対象に対して、422/409等で型・revision・有無を漏洩しない。応答時間/ログ等の側路も正式セキュリティ試験対象。

details は認可済みかつ allowlist で作る。候補キーは対象 field path（原文含めない）、expected/current revision（開示可能時のみ）、reason category、operationId（本人の受付）、public correlation ID。未知キー・CLI stdout・stack・絶対パス・認証情報・全文・AI送信内容は返さない。404の隠蔽と不存在は同じ安全な message/details、診断IDなし。監査ログにもトークンや原文全文を既定で残さない。

retryable は **認可された読取りの再取得を試せる** という候補定義。書込みの再実行許可ではない。従来実装の retryable の意味を無検証で置換しない。GETの一時的未索引だけは画面表示中・同一contextで有限再取得（暫定2回、1秒/2秒）。非表示・scope変更・取消・認証失敗・明示的再構築必要時は停止。回数と時間は前提試験の対象。サーバー応答なしは HTTP 500 を受信したという意味ではなく、クライアント内 transport 状態とする。

## 3. 書込み失敗と結果照合

現行組合せAPIの「API書込エラーでは正本を変更しない」は、**副作用前に拒否または未公開と確定した場合**の保証として整理する候補。公開後に応答が切断された場合やregistry結果保存が失敗した場合には、クライアントから見た失敗が未変更を保証しない。正式文書の矛盾修正には承認を要する。

|観測した状態|表示|許される操作|
|---|---|---|
|400/401/403/404/409/422で新規操作が公開前拒否と確定|未保存 / 拒否理由|入力・最新差分確認。新しい payload は新 requestId。元操作の曖昧な状態を上書きしない|
|送信後応答なし、5xxで副作用有無不明|保存結果確認中|元requestId/action/digestを保ち、現行認可でv0.94受付を照合|
|同一受付で未公開確定|未保存|v0.94の状態・lease・認可に従い安全な再開。または修正した新規操作|
|公開済み、索引未反映|保存済み・索引更新待ち|成功resultを復元、同一世代再索引。保存ボタンの再押下で再公開しない|
|公開済み、索引ready|保存済み|同じ保存結果と現行索引状態を独立表示|
|公開点・整合性観測不能|要復旧|対象projectの書込み停止、復旧手順。未保存とも成功とも表示しない|
|第三head/旧lease|競合/失効|第三headを上書きしない。旧worker結果を採用しない|

既存の成功bodyを勝手に拡張しない。保存済みの確定には既存 newSnapshotId 等の成功result を使い、現行索引状態は別読取りで確認する。head/registry状態が不明なら「保存済み」を表示しない。受付照会の独立 endpoint、 operation_pending の正式 HTTP 形式、index_pending のreadiness取得方法はまだ未決。採用まではv0.94で許された同一リクエストの認可済み照合経路のみに限定し、存在しない API をUI実装で想定しない。

## 4. UIの表示状態と操作制御

|状態|比較ペイン・関連線|入力/操作|
|---|---|---|
|ready|同一scopeで解決済み範囲・線を表示|既存操作を許可|
|empty|完全な検索が成功し真に0件と確定したときのみ「該当なし」|条件変更|
|partial|既取得の範囲/関連線と未解析の範囲を区別。「確定結果0、未確認範囲あり」等|再取得/診断表示。未解析を含む一括承認不可|
|index_pending|正本世代と利用可能な索引世代を区別。旧ペインは旧版と明示|旧版閲覧、同一世代再索引。旧版を根拠に現行を保存不可|
|historical|左右の版・profileを独立表示。異版線は比較由来を明示|履歴閲覧。現行承認への繰上げ不可|
|unavailable|対象ペインのステータスと代替操作。現在認可済みの独立ペインは保持|再認証/再取得等。認可喪失時は当該キャッシュとリンクも消す|
|outcome_unknown / recovery_required|保存状態は不明/要復旧。失敗と実測FAILを区別|危険な再保存を無効化、照合/復旧|
|discarded|遅延応答を現行UIに適用しない|現選択・スクロール・関連線を保持|

ready は選択応答の contextEpoch、selectionToken、project/snapshot/profile、endpoint/resourceが現行要求に一致し、現行認可も確認されていることを前提とする。古い応答のエラーtoastも現在の対象へ出さない。左右のscopeが意図的に違う版比較では各ペインを別contextとして扱う。別snapshotの範囲を通常の同版関連線に使わない。

関連線は両端が同じ表示契約で有効な場合のみ描画。欠落は未解決診断・リンク一覧から辿れるようにする。片端が未取得、画面外、フィルタ除外、アクセス不可、アンカー曖昧、実際の参照欠落を区別する。画面外とフィルタ除外は未解決扱いにしない。以前の座標に線を置き続けること、曖昧な範囲に確定線を描くことは禁止。既存の関連線・左右比較レイアウトを廃止しない。

操作失敗は該当フォーム内、取得失敗はペイン内、索引/接続状態は共通 status bar、診断詳細は既存診断パネル、破壊的競合や復旧停止のみ明示的な確認画面を使う。色のみに依存せずラベルとアイコンを併用。対象範囲・理由・次の操作を表示し、焦点を不必要に移さない。再取得やドック変更でdraft/ピン/スクロールを破棄しない。ただし再認証後の復元は現行認可を通した範囲に限定する。

## 5. 半導体検証における異常区別

- 明示された仕様未定義と資料未収集、RTLパーサ非対応、検証未実行、実行失敗、検証FAIL、旧版のPASSは別状態。API errorの数を仕様漏れ件数に加算しない。
- 同期FIFO Full同時read/writeで原文が取得不能なら期待値をRTLから補完しない。原文・RTLが解決済みでもchecker欠落なら検証未実施。実測FAILを診断のdismissで隠さない。
- エラー/警告/infoと blocking は別軸。blocking解除は適切な現行版・scope・承認済みwaiver等の既存契約を要する。診断一覧の非表示やリンク解除は解除ではない。
- 有効証跡の分母・未確認範囲・未実行件数をCoreから受け取る。complete不明やpartialを0件や100%完了に変換しない。

## 6. 診断の同定、集約、CLI

診断の正規同定候補は ruleId + project/snapshot/profile + 型付きentity/field + artifact/span（存在時）+ 正規化した原因category。実際の digest/ID生成は次の schema レビューで確定する。メッセージ翻訳や表示座標で同一性を変えない。局所診断とプロジェクト全体診断を分離。重複を集約しても元ID・範囲・件数を保存し、別版の診断を現行件数に混入させない。
CLIのexit codeは20の 0/1/2/130 を維持。モデルschema不正・設定/内部エラーは2、検査対象blocking違反は1、利用者中断は130。strictでcomplete=falseを0にしない。複数理由の優先と厳密なexit code選択（complete=false単独等）は正式試験で決定する。CLIの0はコマンド処理成功であり実RTL検証PASSではない。
診断エクスポートは範囲と機密情報の含有確認が必要。project外へ自動送信しない。

## 7. サブスクリプションAI判断欄との接続（後続）

[AI判断Workbench](../ai-harness/ai-review-workbench-contract.md) の右/下ドック、上部3ペイン、Follow/pinを継承。認証失敗、利用上限、ユーザー送信拒否、取込形式不正、引用未解決、旧版回答は異なる表示とする。手動ファイル/クリップボード取り込みは利用可能な共通経路、CLI自動連携は対応・契約確認後のみ。従量課金AI APIやAPIキーを必須にせず、障害による有料API自動fallback禁止。判断欄のエラーは比較画面の利用を妨げない。質問draftを元scopeに固定。遅延回答は認可された元版への候補保存のみ、現行版の判断/承認/PASSに混入しない。根拠の解決失敗は診断を表示して偽の位置へジャンプしない。

## 8. 受入と残件

[固定ベクタ](../../tests/contracts/m2-error-ui-vectors.json) と Python runner `python3 tests/contracts/check_m2_error_ui.py` は22 HTTP分類、11画面状態、27操作×18code=486応答定義との整合を検査。既存13pathの operation定義、Error/Diagnostic schemaの同一性も検査。**参照計算の結果は成功**。実HTTP/ブラウザ/故障注入ではない。runnerの画面分類は合成入力であり権限剥奪やキャッシュ隔離の実装を検証しない。

製品受入の未実行項目（ローカル受入ID）:

|ID|正常/異常対照|期待|
|---|---|---|
|ERR-E01|同一401/404を実HTTPで試験|存在開示不可と不存在の応答が同一、認証失効後に旧キャッシュを見せない|
|ERR-E02|旧GETとM2GETの未索引|500/503それぞれ宣言済みbody、空200で隠さない|
|ERR-E03|公開前拒否 / 公開直後通信断|未保存と結果確認中を分け、二重公開しない|
|ERR-E04|公開済みで索引障害|同一世代再索引、旧結果を現行に混ぜない|
|ERR-E05|左右選択連打と応答逆順|現在のハイライト/線/診断を古い応答で変更しない|
|ERR-E06|0件complete / 0件partial|前者のみ該当なし、後者は未確認表示|
|ERR-E07|参照消滅・曖昧・画面外|誤った座標の関連線なし、診断への導線保持|
|ERR-E08|別タブ同時承認|後着409、draft保持、再preview、無断再送なし|
|ERR-E09|パーサ失敗/実測FAIL/旧PASS|別状態、関連する原文閲覧を継続|
|ERR-E10|認証喪失、再ログイン（別actor）|キャッシュ/保存応答を再利用しない|
|ERR-E11|CLI認証失敗、AI取込不正、遅延回答|右/下ドックの比較画面維持、課金fallbackなし、旧回答を現行へ適用しない（後続）|
|ERR-E12|1280×720/1920×1080/125%/150%、ライト/ダーク|診断と本文、線、操作領域が重ならず、キーボードでも復旧可能|

残件: 正式 code/diagnostic ID と details schema、GET403/503互換方針、registry照会/結果取得の正式API、partial 完全性取得経路、Core/ブラウザの実装、障害注入、認可/情報漏えいとCLI終了コード試験、独立レビュー。既存候補60項目登録完了や前回SQLite17件成功を、今回の製品受入完了に算入しない。
