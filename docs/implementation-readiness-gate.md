# v0.99 実装準備ゲート — 現行main実査と残件判定
実査日: 2026-12-17 (JST)  
基準commit: `452508e3e5122b468e4a7a4407f404bc6b256c83`（v0.98）  
基準tree: `78534d7ca43dada986d12d26e649ca92a0ec2a07`  
判定: **CONDITIONAL GO（W1の調査・非破壊試作のみ） / NO-GO（MVP正式完成・v1.00凍結）**。

本書はv0.89〜0.98の統合候補を現物に照合する準備評価であり、既存規範・機械契約の変更承認、実装受入、リリース許可ではない。ユーザーに新たな技術選定・担当配置を承認されたものとは扱わない。

## 1. 実査した事実
GitHub mainのrecursive treeを取得、truncated=false、468 blob、path重複0、全blob SHA40桁を確認した。2,709,874 bytes。全path・mode・blob SHA・bytesと本文確認範囲は [readiness-blob-inventory.json](readiness-blob-inventory.json) に固定（v0.99自身は対象外）。Git blob SHAとAELのraw SHA256は別物。17ファイルを今回の判定に必要な範囲で本文照合した。全468本文の要求・節監査を実施したという意味ではない。

|領域|blob数|確認できた成果と限界|
|---|---:|---|
|root|2|AGENTS/README。root実行manifestなし|
|docs/|185|Markdown 182 + mockup 3。番号章100、統合候補等。mockupはアプリ動作証拠でない|
|schemas/|4|正式record/projectと組合せ・FIFO vector候補。追加候補の正式採用なし|
|api/|2|openapi.json、combination-openapi-candidate.json|
|db/|3|index-v1.sql、combination-index-candidate.sql、combination-work-state-candidate.sql|
|examples/|175|同期FIFOの実RTL/SVA/正本/sidecar、解析用RTL例、他4 IPの仕様例|
|tests/|97|JSON 72、MJS 23、Python 2。check_ runner 14、その他MJS参照計算/補助11。実行結果とは別|
|合計|468|本番ソース、起動manifest、CI workflow、製品E2E実装をこのtreeから確認できない|

添付ではなくGitHub本体を閲覧。open Issue/PR検索はいずれも0件返却（検索対象・時点内。過去や別branchの成果は評価外）。main以外のbranch、外部実行環境、非追跡ファイル、独立した人の承認記録は未確認。mainでの判断を他branch不存在に拡張しない。

## 2. 現物の契約境界
|対象|正本/既存|候補と昇格条件|
|---|---|---|
|record|schemas/record.schema.json、19|combination-record-candidate、追加10 kind、Review target、canonical vector、Core意味検査、正式migration|
|API|api/openapi.json、20|候補27 path（既存13 + 追加14）。v0.91でpath構造一致を確認済みと報告。全refs/schema/実サーバ契約検査と承認は未達|
|DB|db/index-v1.sql、20|組合せ索引・work-state候補。追加論理表・FS/DB公開journal・復旧・migrationの正式SQL未確定|
|GUI|03/07/21/23/27/29/30|v0.93共通構造、型/画面ID/画面操作、実ブラウザ受入未確定|
|解析|13/19/20/22|v0.94候補技術、SP01〜12の実環境証拠なし。parser/backend/配布は未選定|
|oracle|22、同期FIFO正本、既存contracts|v0.95独立gold/fixture manifest候補。DUT・故障対照・独立レビュー未達|
|性能|05/27/28等|v0.96計測候補。B01<=1500ms、cached選択<=150ms、uncached 10k行open<=500ms。実装測定なし|
|作業管理|11、AGENTS、remaining-work.json|v0.97/98 DAG、gate、TaskManifest論理型。validator/CI/担当確認・Issue変換未実施|

v0.90〜98の「候補」は新しいことを理由に既存正式契約より優先しない。正式schema/API/DDLに無断追加せず、既存MVPを先行。M2の正本変更はG5まで禁止。M3 solver、M4 AI、M5大規模IPをMVPに混ぜない。

## 3. 現物から得た具体的な残留差分（追加指摘候補）
|ID|優先|根拠|実装判断/受入|
|---|---|---|---|
|READY-01|P1|03 UI-006 SHOULDは2560×1440以上の40/35/25の3ペインプリセットを規定、v0.93 §2/末尾では3paneを拡張・未決とする|2paneを先行できるがUI-006を勝手に削除せず、3paneの提供段階と非MUSTとしての受入扱いを明示承認。差分解決まで未達として保持|
|READY-02|P0|03 UI-010 MUSTは複数の承認済み解決済み直接リンクなら最初へ自動遷移、全件を関連箇所バーへ表示。v0.93 §5「複数候補はchooser」は区別不足|承認・解決済み直接リンクと未承認候補を分離。前者は既存の順序/遷移、後者のみなら自動ジャンプせずchooser。混在、順序、全件表示、誤ジャンプ拒否をAT-003/GUI-U10で照合|
|READY-03|P0|fifo-decision-oracle.jsonはreset 2値×pre occupancy 0/4/8×wr/rd 4組で24行。v0.95 §FIFOは正常12条件とreset4要求組を別集計と記載|resetの4要求組を12 pre state付き行の代替にしない。24行（reset=0:12、1:12）、12正常+12 reset、各pre stateを実際に構築。仕様から導出した期待値の構造確認とDUT結果を分離。reset前状態別のptr/data/memory等は別checkpointで確認|
|READY-04|P1|22 §1「RTLとSVAは今後実装」と現物examples/sync_fifo/rtl/sync_fifo.sv・verif/fifo_sva.svが存在する|古い進捗記述を物理ファイル不存在と誤解しない。存在のみでDUT合格・span承認は主張しない。DEV003で正本と対応関係・実行証跡を更新|

READY-01〜04は追加の差分ID案。既存REM/XREVを勝手に増減・閉鎖しない。上記03の規範維持を暫定実装原則とするが、根本変更を正式決定したわけではない。

## 4. FIFOと実行証拠の判定
同期FIFO sidecar 164件：anchors 39 / artifacts 3 / model 1 / obligations 32 / patterns 12 / requirements 11 / traces 66。正本、RTL、SVA、project YAML、READMEも存在。これらは入力データであり検証済み件数ではない。decision oracleはstatus=spec-derived-reference-not-executed、profile=default。今回JSONの24行の組合せキー一意性と全2×3×2×2の直積を静的確認した。期待値全フィールドの正否、span、traceの検証、RTL compile/simulation、SVA実行、mutation detection、性能測定は未実行。

DEV003の提出条件:
- 正本blob/SHA256、profile、DEPTH=8、RTL/SVA/pattern/anchorを固定したmanifest、許容範囲。
- 24行の受理判定、12パタンの各checkpoint、pointer/data/reset/wrapのedge vector、物理memory禁止writeの別観測。
- RTL/SVAの実行コマンド、tool version、seed、exit code、raw log、oracle照合。MUT-01〜12は機能・リンク・証跡の検査層を区別。
- Goldは評価対象RTL実装の出力から作らない。baselineがPASSし、故障注入が期待どおり検出されることを独立レビュー。fixture存在や参照計算だけでDUT PASSにしない。

## 5. 残件台帳の実査
tests/contracts/remaining-work.jsonを基準commitから取得。55項目、全open、M0 7 / M1 8 / M2 16 / M3 9 / M4 8 / M5 7。MVP 31（P0 31）、後続24（P1 24）。数は台帳状態であり工数・実装完成率ではない。現物の存在だけでは閉鎖しない。v0.97の20 DEV・12 waveを維持。55件を無断で別Issueへ大量複製せず、次回G0管理基盤作業でDEV主IssueとREM子作業を対応付ける。

round2の18件（P0 12/P1 6、open 10/candidate 7/verify_current 1、closed 0）を再確認。各候補の閉鎖証拠:
|指摘|先行成果|不足証拠|
|---|---|---|
|XREV2-001|v0.97/round1 M2対応案|全DT/EXP/OPC/GREV/ATの適用性・担当・試験一覧と承認|
|002|v0.94 SP01〜12|OS別再現起動、parser精度/unsupported、ライセンスと決定記録|
|003|v0.92 journal候補|正式DB/FS境界、世代公開、Windows故障注入、復旧|
|004/005|v0.90/91/92|request一意性・再送・run遷移の正式型と競合/再開試験|
|006|v0.90/92|種類別canonical bytes/hash、旧ID互換のgold vectors|
|007/008/009/010|v0.90/93/95|状態軸、粒度、鮮度、非signoffの正式schema/集計とUI/API/CLI一致|
|011/012|v0.92/98|pin/保持/容量不足/本人性の採用と負試験|
|013/014|v0.91/92|正式OpenAPI/DDL、ownership、全ref/SQL/migration実行|
|015|v0.96|fixture生成、固定環境、runner、baseline実測|
|016|v0.99 raw blob inventory (468/468)|節・要求ID・規範性・段階・型・API・DB・受入・review stateの対応台帳、未レビュー残件|
|017|v0.90〜92|旧XREV-008/010/014/015のcanonical vector/Review/正式機械契約・承認|
|018|v0.97/98|M2有限手動範囲とM3〜5遅延・範囲拒否試験|

XREV2-016のraw inventory部分を今回前進させたが、全文棚卸しと独立承認がないためclosedにしない。round1の4件も閉鎖せず、正本における状態変更なし。

## 6. G0〜G7判定と解除証拠
|gate|今回の判定|解除証拠（最低）|責任役割案|
|---|---|---|---|
|G0 基準/棚卸し|PARTIAL|今回のblob inventory + 要求/節/受入表、runnerの依存/実行記録、TaskManifest・競合チェック|契約管理/QA|
|G1 技術決定|NOT MET|SP01〜12のMVP適用結果、実版/lockfile/SBOM/Windows Linux、採否記録|Core担当|
|G2 fixture/gold|PARTIAL|DEV003実fixture、独立gold/承認、DUT正常・故障対照の再現|Oracle/QA|
|G3 M0操作|NOT MET|起動可能Shell、実fixture比較、DEMO表示、ブラウザ操作/画像/DOM証跡|GUI担当|
|G4 M1 Core|NOT MET|loader/parser/index/CLI/APIの既存契約受入、異常系、実span/links|Core/API|
|G5 M2正式契約|BLOCKED|追加kind/状態/Review/canonical、OpenAPI14 path、DDL/移行/journal、M2全AT、XREV P0の契約閉鎖・独立承認|契約管理 + 独立QA|
|G6 M2実装|BLOCKED|G5後の実API/matrix/review/evidence、真理値表/動作組合せ/仕様漏れの有限手動受入|Core+GUI/QA|
|G7 Release|BLOCKED|全適用MUST、実測P0、安全、再現導入、独立レビュー、残存P0 0|Release管理/QA|

G0/G2でpartialを付けたのは一部成果物確認でありgate通過ではない。G0〜G7の通過数は0/8。正式採用/リリース用には未判定を合格扱いしない。

## 7. 直ちに開始する作業（承認済み既存範囲の提案）
AGENTSに基づきW1の3 DEVを先行調査・非破壊試作として扱う。担当名・技術は未確定。作業前に基準commit/既存差分、担当、必読契約、writeSet、テスト、依存をmanifestへ。正式ready/acceptedとは呼ばない。
|DEV|最初の成果|開始時の禁止事項|
|---|---|---|
|001 技術スパイク|版固定の最小loopback起動、SV/Markdown span、SQLite/OpenAPI、OS・ライセンス比較とADR|未評価の技術を正式版・合格と宣言しない|
|002 GUI shell|ブラウザShell・左右比較、実fixture読取のmock adapter、選択/scroll/DEMO明示、ライト/ダーク画像|静止画像だけ、fake PASS、M2候補書込、公式契約変更|
|003 FIFO fixture|既存fixture inventoryと24行・12パタンの独立oracle、実DUT/故障対照、必要な追加観測|RTLに期待を合わせる、既存正本破壊、参照計算をDUT実績にする|

次wave DEV004/007は個別依存と契約確認後。DEV019/020の永続書込はG5までblocked。作業不能時は該当範囲だけblocked、他の安全な作業を継続。CI/runner/manifestの小規模導入を実装と並行して提案する。担当・PR・CIはこの版で実際に作成したとは扱わない。

## 8. 次回の実行順とv1.00条件
1. G0a inventoryを機械検査し、R2-A〜Hの節単位requirement/readSet台帳へ。全対象で未割当・重複・リンク/enum/refs・循環を確認し未レビューを数える。
2. G0b 最小contract runner/TaskManifest validatorと再現コマンドを用意。既存97 testファイルを実行可能/参照/未対応に分類し、skip/未実行/失敗を可視化。既存runnerを実行し生ログを保存する。runner自身の故障も検出。
3. DEV001/002/003でG1〜3の実物作成。共有型の変更を分離、独立QAで照合。DEV依存とREM/ATの不足を明示。
4. G5前にP0契約差分（state/id/API/storage/Review/AT）を正式提案PRとしてレビュー。v1.00正式仕様の判定は、対象規範の全適用要求・機械契約・受入の対応が確定し契約P0が解決し、必要なスパイク・独立oracle証拠と明示承認がある場合のみ。製品リリースは別途G6/G7成立が必要。版番号を根拠に凍結しない。

今回は現行mainのインベントリ、台帳・契約・GUI・FIFOの限定照合と静的な組合せキー検査、準備判定を登録。既存規範を変更せず、実装/ビルド/契約runner/DUT/性能は未実行。全ファイルの内容監査までは行っていない。
